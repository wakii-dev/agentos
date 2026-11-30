# kb-chat-mobile-embed — Stage 1, agent `infra` (T-1 IaC, T-6) — done

> Spec `docs/specs/kb-chat-mobile-embed.md` §4.2, §4.3, §9 · Issue #2544 · branch `feat/2544-kb-chat-mobile-embed`
> Nothing committed. No live write to Keycloak or the cluster (only a GET-only `--plan` on `ain-dev`, below).

## Files

| File | Change |
|---|---|
| `infra/keycloak/provision-embed-client.py` | **new**: reconciles the token-exchange client + IdP permissions (340 LOC) |
| `infra/keycloak/README.md` | new subsection under §(c) "provision-embed-client.py" |
| `infra/helm/agentos-api/values.yaml` | `env:` 5 keys `AGENTOS_EMBED_*`, empty (feature off) · `secrets:` `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET: "REPLACE-ME-EMBED-CLIENT-SECRET"` |
| `infra/helm/agentos-api/values-dev-eks.yaml` | the 5 env values for dev-ci |
| `infra/helm/agentos-api/secret.yaml.example` | the new secret key, placeholder |

No template change: `env:` goes to ConfigMap `agentos-api-config` and `secrets:` goes to Secret `agentos-api-secret`. Both reach the
api container, its init containers and the migrate Job through `envFrom`. The admin client secret uses the same path.

## T-1 IaC: `provision-embed-client.py`

Template: `provision_ain_realm.py`. It reuses its `KC` transport and reporter, `get_token` (master admin, env `KC_ADMIN_USER` /
`KC_ADMIN_PASS` or stdin, never on the CLI), the realm guard (`ain-dev`, anything else needs `--allow-realm`), and the
`_ain_realm_desired.reconcile_client` / `human_mappers` / `BFF_DEFAULT_SCOPES` it imports. It sends only GET, POST and PUT.

Desired state, reconciled idempotently:
1. Client `agentos-embed-<env>` (`--env`, default `dev-eks`, kebab-case checked). Confidential `client-secret`. Standard flow,
   implicit, direct access grants and service accounts are off. `fullScopeAllowed=true`.
2. Mappers = the `agentos-bff` human set: `chain-groups`, `identity-provider`, `agentos-api-audience` (aud `agentos-api`),
   `departments`. Default scopes `basic profile email roles` (`ain-dev` has no `basic`: reported as a note and skipped, the same
   behaviour as for the BFF).
3. Permissions enabled on IdPs `frt-identity` and `frt-identity-lc` (`--idp` repeatable).
   API: `PUT /identity-provider/instances/{alias}/management/permissions {enabled:true}`. The `token-exchange` permission id
   comes from the returned `scopePermissions`.
4. A realm-management client policy `agentos-embed-<env>-token-exchange` that names the client (`POST .../authz/resource-server/policy/client`).
5. That policy is attached to each IdP's `token-exchange` scope permission (`PUT .../permission/scope/{id}`). The body re-sends
   `resources` and `scopes`, because a typed PUT re-sets them.

Fail-loud cases:
- `GET /admin/serverinfo` → `profileInfo.disabledFeatures`. If it contains `TOKEN_EXCHANGE` or `ADMIN_FINE_GRAINED_AUTHZ`, `--apply`
  **refuses before any write** and `--plan` reports a FAIL and exits 1.
- An IdP or `realm-management` that is not found is a FAIL.
- A permission that already holds other policies under a non-AFFIRMATIVE strategy is a FAIL and is not changed. Adding a second
  client policy under UNANIMOUS would deny every client.
- `--apply` ends with a GET-only re-plan that must be all `= ok` (`verify OK`).

The **client secret is never printed.** The run prints the client uuid and where to read the secret: the Credentials tab or
`GET …/clients/<uuid>/client-secret`.

Doc refs are in the script header:
- Securing Apps 24.0.5: §7 (preview; `admin-fine-grained-authz` needed beyond internal→internal), §7.3.1 / §7.4.1 (IdP
  Permissions → token-exchange → client policy), §7.4.2 (request).
- Admin REST 24.0.5: `identity-provider/.../management/permissions` (`ManagementPermissionReference`).
- The authz admin endpoints are missing from the generated REST index, so they were checked against the 24.0.5 source
  `authorization/admin/{ResourceServerService,PolicyService,PolicyResourceService}.java`.

### Run

```bash
python3 infra/keycloak/provision-embed-client.py                 # offline desired state, no creds
KC_URL=https://<keycloak> KC_ADMIN_USER=… KC_ADMIN_PASS=… \
  python3 infra/keycloak/provision-embed-client.py --plan        # alias --check / --dry-run, GET only
… --apply                                                        # after DevOps enabled the features; ends "verify OK"
# prod (T-8): --realm ain-prod --allow-realm ain-prod --env prod
```

### Evidence

- `--help` works. Offline mode prints the JSON desired state. `--env Bad_Env` exits 1, and so does `--realm ain-prod` without `--allow-realm`.
- `ruff check` reports "All checks passed!" (ruff 0.17.4). The sibling scripts are not `ruff format`-ed either, so format was not applied.
- In-memory fake Keycloak, from the scratchpad (not committed, since `services/tests/` was outside this agent's files):
  - plan: 12 create, 2 update.
  - apply: `verify OK — all 14 item(s) = ok`.
  - Second apply: 15 ok, 0 create/update.
  - Features disabled: `REFUSING --apply (nothing written)`.
- **Live GET-only `--plan` on CI `ain-dev` (2026-11-28):**
  - FAIL `TOKEN_EXCHANGE, ADMIN_FINE_GRAINED_AUTHZ DISABLED`.
  - Client absent: create + 4 mappers + 3 scopes.
  - IdPs `frt-identity` and `frt-identity-lc` exist, permissions `enabled: False -> True`.
  - Policy: create + attach ×2.
- **Finding:** the CI Keycloak is behind Cloudflare, which answers `403 error code: 1010` to the default `Python-urllib`
  User-Agent. As a result, `provision_ain_realm.py` (and anything else on `ain._http` / `get_token`) cannot reach the public host
  today.
  - This script installs a urllib opener with UA `agentos-keycloak-provisioner/1.0`, which was verified to pass.
  - `provision_ain_realm.py` was not edited (outside my file list). Suggest a `kind::tech-debt` issue: set that UA in
    `provision_ain_realm._http` / `get_token`.

### Autonomous decisions (for §Design)

1. **Mappers = full human set, not only the audience mapper (spec §4.3.2).** Keycloak mints the exchanged token with the calling
   client's mappers (§7.4.2). With only `aud`, the token would have no `groups`, so there would be no tenant. That breaks R-3
   ("identity identical to a portal SSO login"). The same goes for `fullScopeAllowed=true` (client roles in `resource_access`,
   as on `agentos-bff`).
2. Policy naming is `<client>-token-exchange`, with decisionStrategy UNANIMOUS on the policy (it is a single client). The
   permission's strategy is left alone; see the fail-loud case above.
3. Prod Vault: the secret is **not** a fixed ExternalSecret row. A property Vault lacks fails the whole sync, which would break
   the prod deploy before the embed is turned on. When prod enables the embed, add
   `externalSecrets.extraData: - {env: AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET, path: keycloak, property: embed_client_secret}`.
   This is documented in `values.yaml`.

## T-6 helm

Values used in `values-dev-eks.yaml`:

```yaml
AGENTOS_EMBED_SSO_ISSUER: "https://identity-beta.frt.vn"
AGENTOS_EMBED_SSO_JWKS_URL: "https://identity-beta.frt.vn/.well-known/openid-configuration/jwks"
AGENTOS_EMBED_SSO_CLIENT_IDS: '["rsa-web-lc"]'
AGENTOS_EMBED_SSO_TENANTS: '[{"tenantid":"d1b85f69-…","idp_alias":"frt-identity-lc","group":"/chains/long_chau"},{"tenantid":"e6770008-4aea-4ee6-aede-691fd22f5c14","idp_alias":"frt-identity","group":"/chains/fptshop"}]'
AGENTOS_EMBED_KEYCLOAK_CLIENT_ID: "agentos-embed-dev-eks"
```

- FPTShop `tenantid` `e6770008-4aea-4ee6-aede-691fd22f5c14` comes from the `chain-fptshop` mapper (`oidc-advanced-group-idp-mapper`,
  claim `tenantid`, group `/chains/fptshop`).
  - Source: `~/.claude/skills/keycloak-admin/idp-prod/frt-identity*.mappers.json`.
  - Both IdPs carry both chain mappers.
  - **The repo has no `infra/keycloak/idp-prod/`.** The T-2 test that cross-checks against `idp-prod/*.idp.json` (spec §4.2) needs
    those files copied into the repo first, or it should use a fixture.
- `identity-beta.frt.vn` already appears in the repo (`docs/specs/v3-identity-access-layer.html` F-1). It is the company public
  SSO host, so it is not an internal host under P7.
- **For T-2 (be):** values.yaml ships the four SSO keys as `""`. The config readers must treat `""` as "unset → feature off (503)",
  **not** as malformed JSON that raises.
- The secret stays `REPLACE-ME-EMBED-CLIENT-SECRET` until a real value is supplied. When the issuer is set and the secret is still
  the placeholder, Keycloak answers 401 `unauthorized_client`. The be side should map that to 503 `embed_misconfigured`.

### Render evidence

The command (`--set` stands in for the gitignored real-values file, because the chart fail-guards the DB placeholder):

```bash
helm template agentos-api infra/helm/agentos-api -f values.yaml -f values-local.yaml -f values-dev-eks.yaml \
  --set secrets.AGENTOS_DB_URL=postgresql://dummy-host/db
```

- rc=0 (helm v4.3.1); `helm lint` with the same files: 0 failed.
- ConfigMap `agentos-api-config` contains the 5 values above. `_SSO_TENANTS` and `_SSO_CLIENT_IDS` were checked with `json.loads`.
- Secret `agentos-api-secret` contains `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET`.
- The Deployment `envFrom` is `[configMapRef agentos-api-config, secretRef agentos-api-secret]`.
- With `values.yaml` alone, the 5 keys render as `""` (off).
- The prod overlay render fails on the existing `externalSecrets.db.host` required check. That is unrelated to this change.

### Outside my file list: needed so dev EKS gets the real secret

`infra/helm/bootstrap/install-all.sh` (around line 236) **rewrites** `tmp/dev-eks/secrets/agentos-api.secret.yaml` from scratch on
every run, with a fixed key list. A hand-added `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET` would therefore be wiped by the next
`install-all.sh`, and `deploy-fast.sh --helm api` would then put the placeholder back.

Needed: install-all.sh should append `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET` to that file. It can read the value from one of two
sources, following the `oidc-bff-client.json` pattern in `scripts/lib/dev-eks.sh`:
- an operator-written `tmp/dev-eks/secrets/embed-keycloak-client.json` (0600, `{"client_id","client_secret"}`, fail loud if
  malformed, skip the key if absent);
- or the live `agentos-api-secret` (kept if present).

Until that exists, set it once by hand:
1. Add the line to `tmp/dev-eks/secrets/agentos-api.secret.yaml`.
2. Run `./scripts/deploy-fast.sh --helm api`.
3. Re-check after any `install-all.sh`.

`values-dev-eks.yaml` changes need `deploy-fast.sh --helm api` from the dev machine. The post-merge job only rolls images (P8.1).

## DevOps request (requirements only)

> **Keycloak CI (24.0.5, the server hosting realm `ain-dev`) — then prod (`ain-prod`) before the mobile app goes live:**
> 1. Enable the server features **`token-exchange`** and **`admin-fine-grained-authz`** (both preview in 24.0.5; e.g. start
>    option `--features=token-exchange,admin-fine-grained-authz`, or the equivalent `KC_FEATURES` env of your deployment),
>    keeping every feature already enabled. Restart Keycloak.
> 2. Confirm: `GET /admin/serverinfo` → `profileInfo.disabledFeatures` no longer lists `TOKEN_EXCHANGE` /
>    `ADMIN_FINE_GRAINED_AUTHZ`.
> 3. After that, AgentOS runs `infra/keycloak/provision-embed-client.py --apply` on `ain-dev`. It creates client
>    `agentos-embed-dev-eks`, enables Permissions on IdPs `frt-identity` and `frt-identity-lc`, and grants `token-exchange` to that
>    client only. It does not change the IdPs' config or mappers. For prod, AgentOS sends the same request with
>    `--env prod --realm ain-prod`, or DevOps runs it.
>
> **Config of agentos-api (env.ci, or the dev-EKS chart values / Vault for prod):**
> - plain: `AGENTOS_EMBED_SSO_ISSUER`, `AGENTOS_EMBED_SSO_JWKS_URL`, `AGENTOS_EMBED_SSO_CLIENT_IDS` (JSON list),
>   `AGENTOS_EMBED_SSO_TENANTS` (JSON list of `{tenantid, idp_alias, group}`), `AGENTOS_EMBED_KEYCLOAK_CLIENT_ID`
>   (values for CI as in `infra/helm/agentos-api/values-dev-eks.yaml`; prod: issuer = the prod FRT Identity issuer, client
>   `agentos-embed-prod`).
> - secret: `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET` = the Credentials-tab secret of that client. Prod Vault:
>   `<keyPrefix>/keycloak`, property `embed_client_secret`, wired through `externalSecrets.extraData`.

## Scope

- T-1 (IaC part): ✅ script + README + live plan.
  - ❌ Live apply and the `curl` exchange check are blocked until DevOps enables the features (external wait).
  - ❌ Recording the real error code for an unlinked existing user (§5.3) needs the same, so it moves to T-7.
- T-6 (chart part): ✅ env + Secret wiring rendered.
  - ❌ "env in pod matches on 3 levels" needs the deploy (stage 2) and the real secret (see "Outside my file list").
