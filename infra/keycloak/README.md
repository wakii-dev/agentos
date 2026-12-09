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
| `realm-export.json` (local realm `ho-agentops`, **v2**) | kind via `--import-realm` | dev users (`demo` password) | committed local-only (rotate) |
| `agentos-realm.template.json` (prod + the v3 kind realm `agentos`) | company Keycloak via `provision-keycloak.sh`; kind via the bootstrap ConfigMap | **none** | `${...}` placeholders, CI-injected |
| `seed-local-users.py` (**v3 kind only**) | `infra/helm/bootstrap/install-all.sh` step 7b | clones the v2 demo roster (`demo` password) | none — admin password read from the cluster Secret |

---

## (a-v3) Local — kind cluster `agentos` (v3): `seed-local-users.py`

The v3 realm comes from `agentos-realm.template.json`, which ships **`users: []`** on
purpose: that file is also the PROD artifact, so a dev password in it would ship to
prod, and identity reaches v3 through ETL rather than git. The consequence was
TD-0424 — a freshly bootstrapped v3 cluster had **no way to log in**: no browser
login, no Playwright, no golden run through the ingress.

`seed-local-users.py` closes that for the local sandbox by **cloning** the demo
roster (B decision 2026-10-15: *clone*, do not share v2's Keycloak). It reads
`realm-export.json` (username / email / names / realm roles / groups / `chain` +
`departments`), passes role names and attribute keys through
`contracts/naming-map.json` (which renames neither today, so the roster lands
unchanged), and upserts through the Keycloak Admin REST API.

```bash
python3 infra/keycloak/seed-local-users.py --dry-run   # plan only, no writes
python3 infra/keycloak/seed-local-users.py --apply     # idempotent upsert
```

Why Admin REST and not `users:` in a realm file: `--import-realm` runs only on a
Keycloak's **first** boot, so realm-file users drift on a long-running cluster (the
TD-0211 failure mode). An upsert reconciles on every run — run 1 creates 10, run 2
updates 10, and the user count is asserted to stay exactly 10.

**Guards (fail-closed, before any write).** AgentOS v2 is live on the same machine,
so the script refuses to run unless: the kube context is allowlisted
(`_sandbox_targets.py`: `eks-agentos-dev` only, kind was removed — GitLab #1588) and resolves
to its cluster; no target name (context / namespace / realm)
contains the token `agentops`; and the Keycloak URL provably belongs to this sandbox
— either the script's own port-forward to `svc/keycloak -n agentos-infra` (the
default) or an explicit `--url` on `*.agentos-infra.svc.cluster.local` /
`agentos.test`. A hand-passed loopback `--url` is **refused**: a tunnel the script
did not open cannot be verified. The admin password comes from env `KC_ADMIN_PASS`
or the `keycloak` Secret in `agentos-infra` and is never printed.

**Humans only — no `worker_id`.** Seeded users are people, so the `worker_id`
attribute is dropped if a source user ever carries it:
`services/api/auth.py::_principal_kind` classifies any token with that claim as a
**service** principal, so a human holding it would be silently reclassified. The
service-account user in the export is skipped (Keycloak owns it). Verified on a real
token: `worker_id` is absent while `chain` and `departments` are present.

### Accounts (v3 kind — identical roster to §(a), password `demo`)

`finance.lead` · `finance.approver` · `finance.auditor` · `admin.platform` ·
`workflow.publisher` · `builder.finance` · `builder.tax` — see the table in §(a) for
what each one unlocks; the v3 seeder reproduces that table from the same file, so it
is not duplicated here.

Plus `hr.operator` · `hr.lead` · `hr.approver` (tenant `/chains/fptshop`, one role
each): the three steps of the KB FAQ approval chain, used by the Playwright
`kb-admin` lane (`make e2e-kb-admin`, spec kb-v2-port T-17 / T-21). They were added to
`realm-export.json` for v3; v2's export does not have them.

### Two gotchas this path hit (keep them in mind)

1. **`unmanagedAttributePolicy` must be `ADMIN_EDIT` or `chain`/`departments` vanish.**
   Both realm files declare it as a realm *attribute* (`kc.user.profile.config`), but
   Keycloak 26 reads the user profile from the `declarative-user-profile`
   **component** — so on 26.3.3 the effective policy stayed `DISABLED` (the default),
   users were created fine and read back with `attributes = None`, and every request
   would have failed `tenant_of()` with 403 `NO_TENANT`. The seeder now reconciles the
   policy through `GET`/`PUT /admin/realms/{realm}/users/profile` before writing any
   user, and fails loudly if it does not stick. The prod path does the same:
   `provision-keycloak.sh` step 5d `ensure_user_profile_policy` (GET → PUT → re-GET,
   fail-closed) and `verify()` asserts the effective policy (TD-0425; offline test
   `services/tests/test_provision_keycloak_user_profile.py`). (Note: `DISABLED` is not
   a writable enum value; the default is the field being absent.) **`ADMIN_EDIT`, not
   `ENABLED` (TD-0628):** `ENABLED` lets an end user edit their own unmanaged attributes
   in the account console; `ADMIN_EDIT` keeps admin-REST writes (the seeder, `/admin/users`)
   and blocks end-user contexts. Protocol mappers read the stored `UserModel` attribute
   regardless of the policy (Context7 `/keycloak/keycloak` 26.x; proven on the kind realm,
   see `docs/_handoff/v3-sso-login-s1-a.md`).
3. **Tenant = exactly one `/chains/<tenant>` group (TD-0628).** For a HUMAN token
   `auth_claims._derive_chain` ignores the `chain` claim and reads ONLY the `groups`
   claim; zero or several `/chains/*` groups ⇒ 403 `NO_TENANT`. The `chain` claim is
   honoured only for service tokens (`agentos-runtime*`, `worker_id`) and dev tokens.
   So the template carries `/chains/{fptshop,long_chau}` and a full-path
   `chain-groups` mapper on `agentos-web` + `rai-cowork`; the seeder puts each user in
   exactly the `/chains/<x>` group matching its `chain` attribute (leaving any other
   chain group) and verifies it (`infra/keycloak/_chain_groups.py`).
2. **`firstName`/`lastName` are REQUIRED** (TD-0211). Keycloak's declarative user
   profile reports *"Account is not fully set up"* and ROPC returns `invalid_grant`
   without both. The seeder refuses to create such a user instead of seeding a broken
   account — fix the source export.

### Logging in through the ingress (no `/etc/hosts` edit)

```bash
R="--resolve agentos.test:8443:127.0.0.1"
curl -sk $R -X POST https://agentos.test:8443/api/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"finance.lead","password":"demo"}'
# → 200 {"access_token": "<RS256 Keycloak token>", ...}   (ROPC via the public client agentos-web)
curl -sk $R https://agentos.test:8443/api/auth/me -H "Authorization: Bearer <token>"
# → 200 {"username":"finance.lead","roles":[...],"capabilities":[... 35 keys ...]}
```

`AGENTOS_DEV_AUTH` stays `0` — this is a real Keycloak token, verified via JWKS.
If `/api/auth/me` returns `401 invalid token: Invalid issuer`, the realm's
`frontendUrl` and the api chart's `AGENTOS_KEYCLOAK_ISSUER` disagree → **TD-0426**.

---

## (a) Local — kind / dev (v2 realm `ho-agentops`)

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
- **The `/chains/<tenant>` group is the tenant boundary (TD-0628).** Human tokens
  take the tenant ONLY from exactly one `/chains/<x>` group (mapper `chain-groups`,
  full path); the `chain` attribute/claim (mapper `chain-tenant`) is honoured only
  for service/dev tokens. A user with no chain group is rejected by `tenant_of()`
  (403 `NO_TENANT`). The realm sets `unmanagedAttributePolicy: ADMIN_EDIT` so `chain`
  is admin-writable but not user-editable.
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

## (c) Shared company realm `ain-dev` / `ain-prod` — `provision_ain_realm.py` + `migrate_client_roles_v2_to_v3.py`

Spec `docs/specs/v3-identity-access-layer.html` (R-2, R-3; closes TD-0634). Company
standard = ONE shared realm; AgentOS joins as **clients** in it and never creates its own
realm. IT runs both scripts — the operator runbook (Vietnamese, step by step, how to read
the output) is `docs/devops-deployment/identity-access-runbook.md`. Agents never run them
against `ain-dev`.

### `provision_ain_realm.py` — desired state, non-destructive

| Mode | What it does |
| --- | --- |
| *(no flag)* | Offline: prints the desired-state JSON. No Keycloak, no credentials. |
| `--plan` (alias `--dry-run`) | Connects, **GET only**; one line per item: `+ create …` / `~ update …  [detail]` / `= ok …`, then `summary: N create, M update, K ok, F failed`. |
| `--apply` | Writes, then runs `verify` — a fresh quiet GET-only pass that must find 0 create/update, else `VERIFY FAIL` and exit ≠ 0. |

`--plan` and `--apply` are mutually exclusive. (Before this change `--plan` meant the
offline dump; offline is now the no-flag default.)

- **Realm guard:** default `ain-dev` (or env `KC_REALM`); any other realm needs
  `--allow-realm <same name>`, checked before any HTTP call.
- **`--web-origin` / env `WEB_ORIGIN` is required** for plan/apply, validated as
  `scheme://host[:port]` (no host is hardcoded). `--url` / env `KC_URL`, no default.
- **Credentials:** master-admin from env `KC_ADMIN_USER` / `KC_ADMIN_PASS` or stdin
  `user\npass` — never a CLI flag, never printed. Optional `KC_AGENTOS_ADMIN_SECRET` is
  compared with the live `agentos-admin` secret (equal ⇒ `= ok`; the value is never printed).
- **HTTP:** only GET / POST / PUT (anything else raises); no write when planning; never DELETE.
  Lists (redirect URIs, `post.logout.redirect.uris`) are unioned, never shrunk; a client PUT
  never carries `secret` or `protocolMappers`.
- **Desired state:**
  - client roles on `agentos-api` = `services.api.auth.VALID_ROLES − IMPLICIT_ROLES` (one
    source; `APP_ROLES` is gone). The implicit `tenant.member` is server-derived and is
    **never** a Keycloak role.
  - `agentos-bff` (rendered from `agentos-realm.template.json` with the origin): confidential,
    standard flow **+ direct access grants ON**, redirect `<origin>/bff/auth/callback`,
    post-logout `<origin>/login`, PKCE S256, `fullScopeAllowed: true`, default scopes
    basic/profile/email/roles. Its **secret is not managed** — if the script creates the
    client, align the generated secret with `AGENTOS_BFF_OIDC_CLIENT_SECRET`.
  - `rai-cowork` (`provision-rai-cowork.py::desired_client()` + `fullScopeAllowed: true`).
  - both v3 clients: mappers `chain-groups` (full path), `identity-provider` (session note),
    `agentos-api-audience`, `departments`. A mapper matches by name, else by shape, so a v2
    `groups` mapper counts as `chain-groups` (printed `(as groups)`).
  - legacy clients `agentos-api` / `agentos-runtime-<chain>` / `agentos-admin`:
    **create-if-absent only** (an existing client is not re-shaped — kind's bearer-only
    `agentos-api` stays so); groups `/chains/{fptshop,long_chau}`; `agentos-admin`
    service-account roles incl. `view-clients` + `query-clients`.
  - `agentos-web` is **not managed** (spec prod-readiness R-10): the Portal logs in via
    `agentos-bff`, Cowork via `rai-cowork`. The script never sends DELETE, so an existing
    `agentos-web` (ain-dev) is left as is and a realm without one (ain-prod) never gets it.
    `_chain_groups.HUMAN_CLIENTS` = `agentos-bff` + `rai-cowork` likewise.
  - Verify a remote realm end to end with `verify-pkce-login.py --issuer
    https://<keycloak>/realms/<realm> --app-host <portal-host> [--me-path /api/auth/me]`
    (password prompted, TLS verified, only those two hosts may be contacted).
  - Users are not touched.

Kind (local only — never `ain-dev`):

```bash
ARGS="--realm agentos --allow-realm agentos --url http://127.0.0.1:18080 --web-origin https://agentos.test:8443"
creds | .venv/bin/python infra/keycloak/provision_ain_realm.py $ARGS --plan    # creds() prints admin + pw from the cluster Secret
creds | .venv/bin/python infra/keycloak/provision_ain_realm.py $ARGS --apply   # ends "verify OK"
```

Tests: `services/tests/test_provision_ain_realm.py` (in-memory `FakeKeycloak`).

### `migrate_client_roles_v2_to_v3.py` — ONE-SHOT role copy (OQ-2)

Copies every **direct** client-role assignment of v2 client `agentops-api` (users and
groups, sub-groups included) to the same-named role on `agentos-api`. B decided it runs
**once** at cutover (v2 is being closed); it is still idempotent and dry-run by default.

- `--dry-run` (default) / `--apply`; table `TYPE NAME ROLE ACTION` + `totals: to_assign=N
  already=N unknown=N skipped=N`. A second `--apply` reports `to_assign=0`.
- Valid targets = `VALID_ROLES − IMPLICIT_ROLES` (imported at run time). A v2 role outside it
  ⇒ `UNKNOWN`, never assigned. `platform.admin` held **via a group** is not copied
  (per-user only, OQ-4) ⇒ `WARNING` line + `skipped`.
- Exit `0` ok · `2` unknown > 0 (valid roles are still assigned on `--apply`) · `3` a valid
  role is missing on `agentos-api` (run `provision_ain_realm.py --apply` first).
- Only GET + POST (add role-mapping); never removes. Same realm guard (`--allow-realm`),
  same credential rules, `--url` / `KC_URL` required.

Tests: `services/tests/test_migrate_client_roles.py`.

### `provision-embed-client.py` — token-exchange client of the KB chat embed

Spec `docs/specs/kb-chat-mobile-embed.html` §4.3 (T-1 / T-8). Reconciles, with the same
transport, realm guard, credentials and `+ / ~ / =` reporter as `provision_ain_realm.py`:
confidential client `agentos-embed-<env>` (no standard flow, no direct grants, no service
account; the `agentos-bff` human mappers + default scopes, so an exchanged token carries the
same tenant/roles as a portal login — with one difference on this client only: its
`identity-provider` mapper reads the session note `EXTERNAL_IDENTITY_PROVIDER`, which is the
note a token exchange sets, so the token carries `identity_provider = <alias of the IdP exchanged through>`; the
shared mapper reads `identity_provider`, set by a browser login only, #2727), the **Permissions**
of each portal IdP the API exchanges through (default `frt-identity-lc` and `frt-identity`, one
per tenant; `--idp`, repeatable, replaces that list), and a realm-management client policy attached to their
`token-exchange` permission. The portal IdPs themselves are only read: Store Tokens off on one of
them, or a missing / disabled one, is a FAIL (the aegis gateway reads the company token of a session
through that IdP's broker); `--apply` then refuses before its first write.
GET / POST / PUT only; never removes.

There is no embed IdP any more (#2772). `frt-identity-embed` existed because FRT Identity's
userinfo had no `tenantid`, so the portal IdPs' FORCE `chain-*` mappers stripped the tenant group
on every exchange. Userinfo returns it since 2026-12-07 and the group stays (measured on
CI). The script leaves an existing `frt-identity-embed` alone; delete it by hand once no tenant of
`AGENTOS_EMBED_SSO_TENANTS` points at it. Keycloak 24 does not store the external token on an
exchange by itself: the server needs the `store-exchanged-token` provider (aegis#505).

**The group mappers follow the userinfo spelling.** The `chain-*` mappers of the portal IdPs
(`oidc-advanced-group-idp-mapper`, syncMode FORCE) match the claim name exactly, case included.
A token exchange reads userinfo only; a browser login reads the ID token, then userinfo. On
2026-12-09 FRT Identity renamed the userinfo field `tenantid` to `tenantId` (the token's claim
stayed `tenantid`): the mappers removed the tenant group on every SSO login and every exchange
(`/embed/session` 503) until their key was changed to `tenantId` (#2906). If the field is renamed
again, change the key of the four mappers again; one mapper cannot accept both spellings.

- Needs the Keycloak server features `token-exchange` + `admin-fine-grained-authz` (preview,
  off by default — DevOps). Read from `/admin/serverinfo`: disabled ⇒ `--apply` refuses
  before any write, `--plan` reports a FAIL.
- The client secret is generated by Keycloak and **never printed**; the run prints where to
  read it (Credentials tab / `.../client-secret`). It goes into the API Secret key
  `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET`.

```bash
python3 infra/keycloak/provision-embed-client.py                       # offline desired state
KC_URL=https://<keycloak> python3 infra/keycloak/provision-embed-client.py --plan    # alias --check
KC_URL=https://<keycloak> python3 infra/keycloak/provision-embed-client.py --apply   # ends "verify OK"
# prod: --realm ain-prod --allow-realm ain-prod --env prod
```

### `provision-iframe-host-client.py` — web-host client of the KB chat iframe

Spec `docs/specs/kb-chat-mobile-embed.html` §3d (R-14, AD-27, AD-28, T-15, #2849). A web page that
frames `/embed-kb-chat.html` hands it its own access token of the AgentOS realm; the API accepts it
only with `aud` `agentos-api` + a tenant group. For each `--client <client_id>` (repeatable,
required) the script adds the `agentos-bff` human login mappers (`chain-groups`,
`identity-provider`, `agentos-api-audience`, `departments`) that are absent. The set of clients run
through it **is** the allowlist (AD-27).

- The client must already exist (the web host team owns it: public, standard flow + PKCE, its
  redirect URIs / web origins). Missing ⇒ FAIL; the script never creates a client and never changes
  its settings, roles or scopes.
- A mapper with the same name (or, under another name, the same type + claim/audience) and the
  same desired config ⇒ `= ok`; different ⇒ FAIL, never overwritten. Extra config keys are ignored.
- `--apply` refuses before any write when the GET-only pass has a failure, then POSTs, then
  verifies. GET / POST only.

```bash
python3 infra/keycloak/provision-iframe-host-client.py --client <id>                    # offline desired state
KC_URL=https://<keycloak> python3 infra/keycloak/provision-iframe-host-client.py --client <id> --plan
KC_URL=https://<keycloak> python3 infra/keycloak/provision-iframe-host-client.py --client <id> --apply
# prod: --realm ain-prod --allow-realm ain-prod
```

### Simulated company IdP — removed

`provision-idp-sim.py` (realm `idp-sim` on the local kind Keycloak) and the `sso` E2E lane were
removed with kind (GitLab #1588): dev EKS authenticates against the CI realm, which brokers the
real company IdPs. Read-only redirect-chain check for any environment:
`scripts/sso-smoke.sh <base-url>`.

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

**Baseline (v3, R-1):** a human with exactly one `/chains/<tenant>` group gets the implicit
role `tenant.member` from the API itself (`kb.read`, `intent.route`, `intent.confirm` by
default; editable as data on `/admin/rbac`). A brand-new user therefore needs **no** app role
to use KB chat — IT assigns client roles on `agentos-api` only for extra rights. On the shared
realm, roles are **client** roles of `agentos-api` (see §(c)), not realm roles.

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
