# Keycloak — AgentOS realm, roles & clients

Two artifacts, **one source of truth** for the realm roles / groups / clients /
mappers. The role catalog spans the `finance.* / hr.* / legal.* / ecommerce.*`
domain families plus `platform.admin`, `workflow.publish`, `builder.*` — the
exact set is `VALID_ROLES` (`services/api/auth.py`); a drift test
(`services/tests/test_rbac_role_reconciliation.py`) asserts both realm files
match it, so no literal count is quoted here (counts drift, the test doesn't).
Shared curl/jq helpers live in `kc-lib.sh`, sourced by both
`provision-keycloak.sh` and `scripts/bootstrap_domain_pack.sh` (the per-pack
role/group onboarding path — see `infra/domain_packs/README.md`).

Spec: `docs/specs/keycloak-realm-rbac-bootstrap.html`.

| Artifact | Where | Users | Secrets |
| --- | --- | --- | --- |
| `realm-export.json` (local realm `ho-agentops`) | kind via `--import-realm` | dev users (`demo` password) | committed local-only (rotate) |
| `agentos-realm.template.json` (prod) | company Keycloak via `provision-keycloak.sh` | **none** | `${...}` placeholders, CI-injected |

---

## (a) Local — kind / dev

`realm-export.json` is imported into a Bitnami Keycloak on kind via
`--import-realm`. It carries demo users (`finance.lead`, `admin.platform`, …)
with the `demo` password and the dev web-client redirect URIs
(`localhost:5173`, `localhost:8080`, `agentops.test`). The local web client
keeps `directAccessGrantsEnabled: true` so dev login flows can use the password
grant. **Do not** treat this realm as prod; rotate the committed local client
secrets if they ever leave the dev environment.

### Seeded test accounts (LOCAL ONLY — password `demo`)

These accounts exist **so automated + manual E2E can exercise every permission
tier through the ROPC login (`POST /api/auth/login`) without enabling
`AGENTOS_DEV_AUTH`** (dev-auth in a prod-like cluster is a P0 security finding).
All are committed in `realm-export.json` and imported on a fresh cluster build.

| Username | Password | Tenant (`chain`) | Realm roles | Why it exists (which capability it unlocks for tests) |
| --- | --- | --- | --- | --- |
| `finance.lead` | `demo` | `fptshop` | `finance.tax_lead`, `finance.operator` | Run trigger (`runs.trigger`) + run/detail read (`runs.read_details`) — the default "operator" identity for wizard/run E2E. |
| `finance.approver` | `demo` | `fptshop` | `finance.approver` | **Approver tier** — grants `runs.resolve_unverified` (ER-3 `POST /runs/{id}/answers` → 202) and `approvals.decide`, in the **fptshop** tenant so it can act on fptshop runs. |
| `finance.auditor` | `demo` | `fptshop` | `finance.auditor` | Audit-only reads (`runs.audit_export`, policy read) — negative tests that auditor cannot trigger/resolve. |
| `admin.platform` | `demo` | `long_chau` | `platform.admin` | Platform admin (all admin-floor perms). Deliberately in the **long_chau** tenant so cross-tenant isolation tests exercise two distinct tenants (an fptshop run must 403 for this admin unless admin-bypass applies). |
| `workflow.publisher` | `demo` | `fptshop` | `workflow.publish` | Publish/activate gate tests. |
| `builder.finance` | `demo` | `fptshop` | `builder.finance`, `workflow.publish` | Team-authoring (builder) flow tests. |
| `builder.tax` | `demo` | `fptshop` | `builder.tax`, `workflow.publish` | Team-authoring (builder) flow tests. |

Notes / gotchas (learned 2026-09-14, TD-0174):
- **`firstName`/`lastName` are REQUIRED.** Keycloak 24's declarative user-profile
  treats a user missing them as *"Account is not fully set up"* → ROPC login fails
  with `invalid_grant`. Every seeded user MUST carry both.
- **`chain` attribute is the tenant boundary.** It maps to the token `chain` claim
  (client `agentos-web` → mapper `chain-tenant`); a user with no `chain` is
  rejected by `tenant_of()` (403 `NO_TENANT`). The realm sets
  `unmanagedAttributePolicy: ENABLED` so `chain` is writable.
- **For ER-3 `202` answers E2E**, use `finance.approver` (fptshop): it has
  `runs.resolve_unverified` in the same tenant as fptshop runs.
- **Drift:** a long-running local Keycloak imported an OLDER `realm-export.json`
  (import only runs on first boot). If a seeded account 401s, the running realm is
  stale — re-import the realm (recreate the Keycloak pod / PVC) OR recreate the
  users via the Keycloak admin API to match this file. Do NOT paper over it with
  `AGENTOS_DEV_AUTH=1`.

## (b) Prod — company CI

The company already runs Keycloak. We never ship dev users or committed secrets
to prod. Instead, CI runs `provision-keycloak.sh`, which renders
`agentos-realm.template.json` with env-provided values and provisions the realm
**idempotently** into the company's existing Keycloak.

### Provisioning flow (`provision-keycloak.sh`)

Pure `curl` + `jq` + `envsubst` (portable; no `kcadm` binary). Fail-closed —
any HTTP ≥ 400 aborts; secrets/tokens are never echoed.

1. **Validate env** — every required var must be set (fails listing any missing,
   without printing values).
2. **Admin token** — `admin-cli` password grant against `/realms/master`.
3. **Render template** — `envsubst` substitutes only the known `${...}` vars; the
   result is validated as JSON.
4. **Ensure realm** — `GET /admin/realms/$KC_REALM`:
   - `404` → `POST /admin/realms` with the full rendered realm (creates
     everything).
   - `200` → `POST /admin/realms/$KC_REALM/partialImport` with
     `{ifResourceExists: "OVERWRITE", roles, groups, clients}` — reconciles on
     every run (re-runnable, no drift).
5. **Set confidential secrets** — for each runtime client, look up its UUID and
   `PUT clients/{id}` with the secret from CI env (secret never persisted in the
   template at rest).
6. **Verify** — assert every realm role in the rendered template is present
   (the expected set is derived from the template at verify time — no
   hand-maintained list to drift), `agentos-web` + `agentos-api`, the
   `agentos-web` `chain` attribute mapper + `agentos-api` audience mapper, and
   the `worker_id` claim mapper on every runtime client
   exist. Exit non-zero on any gap. Prints a counts-only success summary.

### `worker_id` claim (AgentOS, new)

`worker_id` identifies the **digital worker** (`workers.worker_id`) behind a
service token. v2 had **no** `agent_id` mapper at all — the claim was only read
opportunistically by the API — so in AgentOS this is a NEW protocol mapper
(SDD ch.2.4 / B-P1-05), declared in the realm template as `worker-id`
(`oidc-usermodel-attribute-mapper`, user attribute `worker_id` → claim
`worker_id`, access token only).

Two deliberate constraints:

- **Runtime clients only.** It is declared on `agentos-runtime*` and NOT on
  `agentos-web`, because `services/api/auth.py::_principal_kind` classifies any
  token carrying this claim as a **service** principal — putting it on the human
  web client would silently reclassify logged-in users.
- **User attribute, not hardcoded.** A runtime service-account user without the
  `worker_id` attribute yields **no** claim, so behaviour is identical to today
  until a worker-scoped runtime identity is provisioned.

`upsert_clients` sends `protocolMappers` only when it **creates** a client, so a
realm that predates this mapper will not gain it on re-run; the verify step above
is what surfaces that (fail-closed) instead of issuing identity-less tokens.

### CI job — `keycloak-provision`

In `.gitlab-ci.yml`, `deploy` stage, `image: alpine:3.20` (installs
`bash curl jq gettext`). Gated: `when: manual`, default branch only.

Required CI/CD variables (Settings → CI/CD → Variables; mark **masked +
protected**; values live ONLY in CI, never in the repo):

| Variable | Example / meaning |
| --- | --- |
| `KC_URL` | `https://keycloak.company.com` (no trailing slash) |
| `KC_ADMIN_USER` | admin-cli user with `manage-realm` / `manage-clients` |
| `KC_ADMIN_PASSWORD` | admin-cli password (masked) |
| `KC_REALM` | target realm name, e.g. `agentos` |
| `WEB_ORIGIN` | SPA origin, e.g. `https://agentos.company.com` |
| `KC_FRONTEND_URL` | Keycloak frontend URL for this realm |
| `RUNTIME_SECRET` | `agentos-runtime` confidential secret (masked) |
| `RUNTIME_FPTSHOP_SECRET` | `agentos-runtime-fptshop` secret (masked) |
| `RUNTIME_LONGCHAU_SECRET` | `agentos-runtime-long_chau` secret (masked) |

### App wiring (per-env)

The API reads (`services/api/config.py`):

- `AGENTOS_KEYCLOAK_ISSUER` = `$KC_URL/realms/$KC_REALM`
- `AGENTOS_KEYCLOAK_JWKS_URL` = `…/protocol/openid-connect/certs`
- `AGENTOS_KEYCLOAK_AUDIENCE` = `agentos-api`

Per-env Helm overlays (`infra/helm/values-*.yaml`,
`infra/helm/regions/values-*.yaml`) carry these as **placeholder** URLs
(`https://<company-keycloak>/realms/agentos`) that CI overrides per environment.
They are non-secret identifiers, not credentials.

---

## User & tenant management (company-owned)

The provisioner guarantees the **groups, roles, and the `chain` mapper exist**.
The company then:

1. Creates users in its Keycloak (or federates from AD/LDAP).
2. Assigns each user to the matching **group** (group name == role; the group
   grants that realm role). The role/group families:
   `finance.{tax_lead, operator, approver, auditor, bank_ops}`, `platform.admin`,
   `workflow.publish`, `builder.{finance, tax}`, `hr.{lead, operator, approver,
   auditor}`, `legal.{lead, operator, approver, auditor}`,
   `ecommerce.{lead, operator, approver, auditor}` — exact set = `VALID_ROLES`
   (drift-tested).
3. Sets the `chain` user attribute (`fptshop` or `long_chau`) — the tenant
   boundary surfaced as the `chain` JWT claim via the `chain-tenant` mapper.

No per-user config ships in this repo.

---

## Security posture

- **Prod web client** (`agentos-web`) keeps `directAccessGrantsEnabled: true`
  with PKCE `S256` configured. The app's `/auth/login` (active when
  `DEV_AUTH=false`) issues tokens via the password (ROPC) grant against this
  client — there is no authorization-code/PKCE redirect flow in the SPA, so
  disabling direct access would break every prod login. This matches the local
  realm. (Future hardening: migrate the SPA to authorization-code + PKCE, then
  flip this to `false`.)
- **Secrets are CI-injected**; the prod template contains only `${...}`
  placeholders. No secret literal lives in this repo for prod.
- **Rotate the committed local secrets** in `realm-export.json` if that realm
  is ever exposed beyond the dev kind cluster.
- The realm registry / group is not the security boundary on its own — the API
  binds the tenant from the verified JWT `chain` claim (`tenant_of`,
  fail-closed).
