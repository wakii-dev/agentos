# v3-sso-login — Stage 1 · Agent B (API) — done

> Spec `docs/specs/v3-sso-login.html` · T-2 + T-8 backend · R-2, R-5, R-8 · 2026-10-21 · not committed

## Harness map
Governance (IdP allow-list as platform data, admin gate + audit) + Security (public route leaks
only enabled `{alias,label}`; alias pinned to a URL-safe pattern before it reaches a URL).

## Files
| File | Change |
|---|---|
| `services/api/config_infra.py` | `IDP_ALIAS_PATTERN`, `get_keycloak_idp_aliases()` — parses env `AGENTOS_KEYCLOAK_IDP_ALIASES` |
| `services/runtime/sso_provider_store.py` | **new** — the store (canonical `tenant_config` row under `__platform__`, like `governance_policy_store`; **no migration**) |
| `services/api/sso_idp_verify.py` | **new** — check that the alias exists on the realm (public broker endpoint) |
| `services/api/routes_admin_sso.py` | **new** — admin API; mounted through `routes_admin_flags.router` (1 `include_router`, so `app.py` is untouched) |
| `services/api/routes_admin_flags.py` | +6 lines: mounts the SSO sub-router |
| `services/api/routes_auth.py` | boot validation, `GET /auth/providers`, `/auth/me` +2 fields |
| `services/api/auth.py` ⚠️ | outside the listed ownership: +6 lines, `Principal.identity_provider` set in `principal_from_claims`. Needed because `/auth/me` reads the Principal, and `auth_claims.py` belongs to agent A. Does not touch `_derive_chain`. |
| `services/api/error_registry.py` ⚠️ | +1 code `SSO_PROVIDER_NOT_FOUND` (404) |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` | 4 paths, 8 schemas, tags `auth` / `admin-sso`, response `ServiceUnavailable` |
| `services/tests/test_sso_providers.py` | **new**, 35 tests |

## Contracts (field by field)

### `GET /auth/providers` — PUBLIC (`security: []`, no bearer)
Core path: `/auth/providers`. Through ingress: `/api/auth/providers`. Schema `AuthProviders`; `additionalProperties: false` everywhere.
```
{ "authority": string,                 // settings.keycloak_issuer (the iss core verifies)
  "providers": [ { "alias": string,     // ^[a-z0-9][a-z0-9._-]{0,63}$  → use as kc_idp_hint
                   "label": string } ]  // 1..80 chars, button text
}
```
- Only `enabled === true` entries are returned, sorted by `(order, alias)`.
- `enabled`, `order`, `updated_*` and disabled entries never appear.
- `client_id` is not returned: the BFF owns its own client (`AGENTOS_BFF_OIDC_CLIENT_ID`).
- **BFF allow-list = `providers[].alias`.** Cache it for a short time. A stored row that is corrupt gives a 500 (fail loud); it never gives an empty list.
- TS type: `components["schemas"]["AuthProviders"]`.

### `GET /auth/me` — bearer. Schema `AuthMe`
```
{ username: string, email: string, name: string, roles: string[], groups: string[],
  capabilities: string[],
  tenant_id: string | null,          // NEW — server-derived (agent A, R-1); null = no unit
  identity_provider: string | null } // NEW — session-note claim `identity_provider`; null = password login
```
- `/auth/me` does **not** return 403 when there is no tenant: it returns 200 with `tenant_id: null`, the same as v2.
- So the BFF callback must map `tenant_id == null` to the page "Tài khoản chưa được gán đơn vị" (R-4). Other tenant-scoped routes still return 403 `NO_TENANT`.

### Admin — all routes require `admin_flags.manage`
- No token → 401. Non-admin → 403.
- Errors use the canonical problem body (`code` field).
- BFF path: `/bff/api/admin/sso-providers…` (proxy).

**Entry `SsoProvider`**
```
{ alias: string, label: string, enabled: boolean, order: integer 0..1000,
  updated_by: string|null, updated_at: string(date-time)|null }
```
`updated_by` and `updated_at` are null for an env seed that has not been saved yet.

| Verb + path | Body | 2xx | Errors |
|---|---|---|---|
| `GET /admin/sso-providers` | – | 200 `{providers: SsoProvider[], source: "db"\|"env"}` (enabled **and** disabled, ordered) | 401/403 |
| `POST /admin/sso-providers` | `{alias, label, enabled?=true, order?}`. Extra fields → 422. No `order` → placed last. | 201 `SsoProvider` | 409 `RESOURCE_CONFLICT` (alias already listed) · 422 `VALIDATION_ERROR` (bad body, or `field=alias` when the alias is **not on the realm**) · 503 `KEYCLOAK_UNAVAILABLE` (realm unreachable; nothing saved) |
| `PATCH /admin/sso-providers/{alias}` | `{label?, enabled?, order?}`. Omitted field = keep. Alias cannot change. | 200 `SsoProvider` | 404 `SSO_PROVIDER_NOT_FOUND` · 422 / 503 as POST. The realm is re-checked only when the entry goes from disabled to enabled. |

- **Disable** is `PATCH {"enabled": false}`. There is **no delete** (soft-delete).
- **Audit:** `admin.sso_provider.create` and `admin.sso_provider.update`, with actor = admin username and payload `{alias, before, after}`.

## Store and seed semantics (R-8)
- The list is stored as one row: `tenant_config(__platform__, "auth.sso_providers")`, holding a JSON array of `SsoProvider`.
- It reads through `sot_cache`, which is invalidated on write, so a change is live on every replica without a redeploy.
- While there is no row, the env seed is served (`source: "env"`). The first admin write saves seed + change into the row; after that the env value is ignored.
- Concurrent edits: the last write wins. Both edits are audited.

## Env `AGENTOS_KEYCLOAK_IDP_ALIASES` (seed; for the env.ci MR, T-5)
- Format: `[{"alias":"frt-identity","label":"FPTShop"},{"alias":"frt-identity-lc","label":"Long Châu"}]`.
- The v2 shape with `key` is also accepted; `key` is ignored.
- Malformed JSON, a non-list, missing or empty fields, unknown fields, an alias outside the pattern, or a duplicate → `ValueError` at import of `routes_auth`, so the API does not boot.

## Realm check (broker endpoint)
- Call: `GET {AGENTOS_KEYCLOAK_INTERNAL_URL or issuer}/broker/<alias>/endpoint?state=probe&code=probe`, with no redirects and a 5 s timeout.
- Metrics: `agentos_external_calls_total{service="keycloak",operation="idp_verify"}` and the latency histogram.
- Result: 404 → not on realm; other 2xx–4xx → exists; 5xx or transport error → unavailable (fail loud, never treated as "yes").
- Checked by hand on 2026-10-21:
  - local kind, unknown alias: 404 JSON.
  - `ain-dev`, `frt-identity` / `frt-identity-lc`: 400 with the dummy params, 502 from the Cloudflare edge without them (that is why the params are sent).
  - `ain-dev`, unknown alias: 404.
- The admin client is not used, because `agentos-admin` does not have `view-identity-providers`.

## Tests (port 5434, `-n 0`)
```
services/tests/test_sso_providers.py ............ 35 passed in 13.06s
related regression (test_auth*, admin_tenant_flags, admin_policies, error_registry/contract
  slices, endpoint_auth, config_sot_p3, scripts/ci/tests/test_contract_shapes) 247 passed, 1 failed
  └ test_contract_shapes::test_workflow_acks…[update_workflow] — PRE-EXISTING: also red on a
    clean HEAD worktree (route source has no `update_workflow`); not touched here.
make contracts-gen  → 3 languages ok
contracts/check.sh  → OK in sync, run against a scratch index that holds contracts/. The real
  index is untouched; a plain `make contracts-check` reports drift until contracts/generated is staged.
ruff: clean · lint-guardrails: PASS (warnings are pre-existing) · error-contract baseline: passed · secret-scan: CLEAN
```
- Reverting each fix turns its test red. Checked by temporarily removing each fix:
  - disabled-entry filter → 2 red;
  - boot validation → 1 red;
  - audit → 2 red;
  - admin dependency → 1 red;
  - `/auth/me` fields → 2 red.

## Open items for later stages
- BFF (C): expose `/bff/auth/providers` with the same `{providers:[{alias,label}]}` shape. Whether to also forward `authority` is up to BFF. Validate `idp` against the cached alias list.
- UI (D): the admin panel uses the admin routes above. Show `source` ("chưa lưu — đang dùng giá trị env") and map `422 field=alias` to the alias field.
- Not done: E2E on kind (S3), and docs, tracker and TECHDEBT (not in this slice).
