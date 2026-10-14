# Handoff — AgentOps → shared `ain-*` Keycloak realm (SSO consolidation)

> Date: 2026-07-07 · Env: CI (`ci-agent.frt.vn` / `ci-keycloak.frt.vn`) · Status: **DONE + LIVE (verified)**
> Scope: move AgentOps off its own `ho-agentops` realm onto the company-shared `ain-*`
> realm (one account per user, SSO). `ain-dev` for CI; `ain-prod` for prod later.

## 1. Outcome (what works now)
- 24 users migrated `ho-agentops` → `ain-dev`; users log in at `ci-agent.frt.vn/login` and can **create teams + run workflows**.
- Verified end-to-end via real `/auth/login`: `finance.lead`(fptshop), `admin.platform`/`dieudph`/`khangvd4`(long_chau) → token carries `chain` + app roles → FE guard PASS, API derives tenant.

## 2. What changed

### 2.1 App code (merged to `ci`, in the running image)
- `services/api/auth.py`
  - `_extract_roles()` — unions dev top-level / `realm_access.roles` / **client roles** `resource_access[<audience>].roles`. App roles are **client roles** on `agentops-api` in the shared realm (not realm roles).
  - `_derive_chain()` — tenant from explicit `chain` claim **OR** exactly-one `/chains/<x>` group; **FAIL-CLOSED** (0 or >1 → deny; no default tenant).
- Tests: `services/tests/test_auth_chain_roles.py` (11, standalone-runnable). Backward-compat: dev + legacy `ho-agentops` tokens unchanged.
- MRs: **!344** (auth + provision script), **!345** (migrate script), **!346-ish** (migrate credential-list output). All merged to `ci`.

### 2.2 Keycloak `ain-dev` state (persistent — NOT tied to app deploy)
Provisioned via `infra/keycloak/provision_ain_realm.py`:
- Clients: `agentops-web` (public, PKCE, **ROPC/directAccessGrants enabled** for the API's `/auth/login`), `agentops-api` (confidential resource server / audience), `agentops-runtime-fptshop`, `agentops-runtime-long_chau` (service accounts + `realm-management:view-users`).
- `agentops-api` **client roles** = the 26 app roles (`finance.*`, `builder.*`, `platform.admin`, `workflow.publish`, `hr.*`, `legal.*`, `ecommerce.*`, `marketing.*`).
- Groups `/chains/fptshop`, `/chains/long_chau` = the tenant (HARD isolation boundary).
- `agentops-web` token mappers: **groups** (full path), **aud=agentops-api**, **chain** (user-attribute → claim).
- **User Profile**: declared a `chain` attribute (ain-dev uses Declarative User Profile which silently DROPS undeclared attributes — this is why the `chain` claim was initially empty).

Migrated via `infra/keycloak/migrate_users_ho_to_ain.py` (idempotent, non-destructive):
- 24 users created (0 pre-existing). Each: profile + `chain` attribute + `/chains/<chain>` group.
- 7 seed/role accounts kept their original password (plaintext lived in the repo `realm-export.json`).
- 17 real users got a per-user password (permanent, no forced reset — the FE login is ROPC and can't do a browser reset flow). **Credential list was delivered to the operator separately (not in the repo).**
- 17 real users granted `builder.finance` + `workflow.publish` (create team + run/publish).

### 2.3 CI runtime config (live)
- Configmap `agentops-api-config` (ns `ho-agentops`): `AGENTOPS_KEYCLOAK_ISSUER` / `JWKS_URL` / `INTERNAL_URL` → `.../realms/ain-dev` (was `ho-agentops`). Live direct-env override removed so the configmap is the single source. Login flow = FE `/auth/login` → API ROPC (`agentops-web`) → `ain-dev`.

## 3. Persistence / redeploy
- **No redeploy needed** — live now. Survives a normal rollout (configmap has ain-dev; image has the auth code; Keycloak state is server-side).
- **One caveat**: if the CI configmap `agentops-api-config` is **GitOps-synced from an external DevOps repo** (source still says `ho-agentops`), a re-sync will overwrite the 3 keycloak keys. → DevOps should set `AGENTOPS_KEYCLOAK_{ISSUER,JWKS_URL,INTERNAL_URL}=.../realms/ain-dev` in that source for permanence.
- Local dev (kind) is untouched — keeps its own `ho-agentops` realm export.

## 4. Pending follow-ups
1. **DevOps GitOps source**: mirror the 3 `AGENTOPS_KEYCLOAK_*` keys → `ain-dev` (permanence, per §3).
2. **Browser-session / portal-capture (worker)**: the `agentops-runtime-fptshop/-long_chau` clients in `ain-dev` have NEW secrets. Update the worker's `AGENTOPS_KEYCLOAK_CLIENT_SECRET_FPTSHOP/_LONG_CHAU` to the ain-dev SA secrets to re-enable that feature. (Not needed for login / teams / runs.)
3. **`ain-prod`**: run the same provision + migrate against `ain-prod` at prod cutover; flip prod config.
4. **Decommission**: after cutover is confirmed, delete realms `ho-agentops` and `ho-agentops-uat` on `ci-keycloak`.
5. **17 users' password reset**: they can change their initial password anytime via the account console (optional).

## 5. Operational runbook (re-run / prod)
Run from a host with network access to Keycloak (the `agentops-api` pod can reach it) + master-admin creds via env/stdin — never on the CLI.
```bash
# provision clients/roles/groups/mappers (idempotent, non-destructive)
KC_URL=https://<kc-host> KC_ADMIN_USER=admin KC_ADMIN_PASS=... \
  python infra/keycloak/provision_ain_realm.py --realm ain-dev --dry-run   # then --apply
# migrate users (seed keep pw; others per-user temp pw + list). For frictionless real
# users, feed a `kc.sh export --realm ho-agentops --users <file>` (hashed) via --creds-export.
KC_URL=... KC_ADMIN_USER=... KC_ADMIN_PASS=... \
  python infra/keycloak/migrate_users_ho_to_ain.py --source ho-agentops --target ain-dev \
    --creds-export infra/keycloak/realm-export.json --dry-run   # then --apply
```
`--plan` prints the provision plan offline (no KC, no creds).

## 6. Key facts / gotchas
- **Login = ROPC** (`/auth/login` → password grant on `agentops-web`), NOT browser PKCE → `agentops-web` MUST have `directAccessGrantsEnabled=true`; forced password-reset (`UPDATE_PASSWORD`) BLOCKS ROPC, so migrated users use permanent passwords.
- **Tenant claim**: FE `jwtChain()` reads the token `chain` claim; backend `_derive_chain` reads `chain` claim OR `/chains/<x>` group. Both are satisfied (chain attribute declared + mapper). Groups are the management surface; the `chain` attribute mirrors it for the claim.
- **Declarative User Profile** on `ain-dev` drops undeclared attributes — any new user attribute (like `chain`) must be declared in the realm user-profile first.
- Repo `infra/keycloak/realm-export.json` = LOCAL/kind seed only (has plaintext seed passwords); it is the `--creds-export` source that let the 7 seed accounts keep their password.

## 7. Post-migration follow-up (2026-07-08) — WS auth was missed

**Symptom:** recording/browser-capture broke with FE "Server browser has not sent any frames yet."
**Root cause:** MR !344 moved app roles from `realm_access` → CLIENT roles
(`resource_access[<audience>].roles`) and updated the HTTP `current_principal`
(`_extract_roles`), but the **two WebSocket authenticators**
(`routes_sessions._ws_authenticate` + `_recording_shared.ws_authenticate`) still
read `realm_access` only → their principals carried zero app roles → `sessions.manage`
denied → WS closed 4003 → no frames. (This was a DIFFERENT issue from the browser-pool
`:80→:9333` fix, which was replay-side.)
**Fix:** MR !351 pointed both WS authenticators at `_extract_roles`/`_derive_chain`;
a follow-up DRY MR collapsed all three claim→Principal mappings into one helper
`services/api/auth.py::principal_from_claims` so a future realm/role-model change is
made in exactly one place. Regression test: `services/tests/test_ws_auth_client_roles.py`.
**Verified live** (api `ci-10121`): WS principal roles include `finance.tax_lead`/`platform.admin`,
`sessions.manage=True` for both WS authenticators; worker kept `ain-dev` + browser-pool `:9333`
across the redeploy (source-of-truth fix held).
**Lesson:** when changing the realm/role model, grep + test EVERY auth reader
(HTTP + every WS `*authenticate` + download-token + SSE), not just `current_principal`.
