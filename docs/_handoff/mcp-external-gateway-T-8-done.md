# mcp-external-gateway — T-8 done (EB-oauth, Stage B)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/mcp-external-gateway` · **not committed** · no kind used
> (no T-8 step needs the cluster; the real gateway path is T-10/T-3).

## Harness location (§13.1)
- **Components:**
  - **Security**: state + PKCE; tokens kept only in the vault; nothing in a response, log or model context.
  - **Governance**: owner-bound consent, one row per vendor account, refresh/rotate/revoke.
  - **Tool**: hidden admin tools of the ONE adapter. A vendor is described only by profile data.
- **Templates followed:**
  - `routes_mcp_credentials` + `_mcp_credentials_view` (X1 `_tenant`, hand-validated secret bodies, canonical problems);
  - `routes_mcp_endpoints` (admin + reason + audit);
  - `mcp_credentials.py` writers;
  - `mcp_endpoints_ddl` ↔ migration split;
  - FE `CredentialRegisterForm` / `CredentialList` / `McpEndpointsPanel`.
- **Canonical paths reused:**
  - `api_credentials.api_secret_key` / `op_ref` + `SessionVault` (one vault);
  - `mcp_credentials` table + `skill_credential_bindings` + `revoke_credential` + readiness resolver;
  - adapter `Upstream` + `GuardedTransport` (one HTTP door, allow-list on every request);
  - `vr_mapping` (one template language);
  - `mcp_wire.call_tool` (the gateway caller);
  - FE `lib/http.call` + TanStack Query + router `useSearchParams`.

## Files
**New:**
- adapter:
  - `connectors/agentos-mcps-template/servers/vendor-rest/vr_oauth.py` (355 LOC)
  - `vr_oauth_spec.py` (224)
  - `oauth_catalog.json`
- runtime:
  - `services/runtime/tools/vendor_oauth.py` (407)
  - `vendor_oauth_ops.py`
  - `vendor_oauth_store.py`
  - `vendor_oauth_ddl.py`
  - `services/runtime/migrations/vendor_oauth.py`
- api:
  - `services/api/routes_vendor_oauth.py` (235)
  - `routes_vendor_profiles.py`
- FE:
  - `services/ui-v2/src/lib/vendorOAuthApi.ts`
  - `components/connections/VendorConnectForm.tsx`, `VendorConnectionTable.tsx`, `VendorConnectionsSection.tsx`, `vendorConnections.test.tsx`
  - `pages/admin/mcp/VendorProfilesPanel.tsx`, `VendorProfileForm.tsx`, `VendorProfilesPanel.test.tsx`
- tests:
  - `services/tests/test_ext_t8_oauth_adapter.py`
  - `test_ext_t8_vendor_oauth_flow.py`
  - `test_ext_t8_routes.py`

**Edited:**
- schema and generated code:
  - `contracts/schemas/vendor-profile.schema.json` (`auth.token_placement` per T-5 IR-2, plus the OAuth request shapes)
  - `contracts/generated/{ts,python,rust}/schemas.*` (regenerated)
- profiles: `services/runtime/workforce_seed/vendor_profiles/{meta-pages,meta-instagram,tiktok-shop,tiktok-ads,zalo-oa}.json` and `synthetic/acme-social.json` (OAuth data only)
- adapter:
  - `server.py` (mounts `/vendor-oauth/mcp`; the key `vendor-oauth` is reserved)
  - `vr_auth.py` (optional Secret file `client_id`)
  - `Dockerfile`
  - `tests/test_server_live.py`
- T-5 tests:
  - `services/tests/test_ext_t5_vendor_data.py`: `PENDING_SCHEMA_FIELDS` shim and its canary removed; now seeds the REAL dirs
  - `test_ext_t5_adapter_engine.py`: the second strip removed
- runtime:
  - `services/runtime/migrations/__init__.py` (+2 lines, 497 LOC)
  - `tools/mcp_credentials.py`:
    - `_META_COLS` gains the kind and account columns;
    - PAT rotate refuses vendor rows;
    - revoke also revokes `refresh_vault_ref`;
    - no manual reminder for refreshable rows.
  - `tools/mcp_credentials_jobs.py` (`run_vendor_refresh_job`)
- api:
  - `services/api/_mcp_credentials_view.py` (`credential_out` + kind/account; server `zone`)
  - `routes_mcp_endpoints.py` (`zone`, `allowed_hosts` in the body, `zones` in the list — T-4 IR-2)
  - `config_integrations.py` (`get_portal_public_url`, env `AGENTOS_PORTAL_PUBLIC_URL`)
  - `_app_bootstrap.py` (2 routers)
- FE:
  - `MyConnections.tsx`, `AdminMcpServers.tsx`, `CredentialRegisterForm.tsx` (hides zone=external), `McpEndpointForm.tsx` (Vùng + Host)
  - `lib/mcpCredentialsApi.ts`, `lib/mcpEndpointsApi.ts`, `McpEndpointsPanel.test.tsx`
- docs: `docs/guide/user-guide.html` (#my-connections-vendor, #admin-vendor-profiles) and `agentops-user-guide.html` (#s6b-connections-vendor, #s7-vendor-profiles)
- spec: T-8 row + AD-T8-1

## Contracts / shapes
**Hidden tools** (server `vendor-oauth`, catalog `oauth_catalog.json`; the token goes in `X-Vendor-Token`, never in an argument):

| Tool | Input | Output |
|---|---|---|
| `oauth_authorize_url` | `{server_key, redirect_uri(https), state, code_challenge?}` | `{authorize_url, pkce, callback_params}` |
| `oauth_exchange_code` | `{server_key, code, redirect_uri, code_verifier?, callback?}` | `{server_key, accounts:[{account_ref, account_kind, display_name, access_token, refresh_token\|null, expires_in\|null, refresh_expires_in\|null, scopes}]}` |
| `oauth_refresh` | `{server_key}` + header = refresh token | `{access_token, refresh_token, expires_in, refresh_expires_in, scopes}` |
| `oauth_revoke` | `{server_key}` + header = access token | `{revoked, vendor_supported}` |

**Profile `auth.oauth` additions** (data; RFC 6749/7636 defaults when absent):
- `scope_separator` space|comma
- `authorize_params`
- `callback_params`
- `exchange`, `upgrade`, `refresh_request`, `revoke`: each `{url_from token_url|base_url, path, method, encoding query|form|json, params, headers, returns{access_token, refresh_token, expires_in|expires_at, refresh_expires_in|refresh_expires_at, scope, account_ref, display_name}, error_code_path, success_codes}`
- `accounts`: `{from request|token_answer|callback, request{path, query}, list, map{account_ref, display_name, access_token}, account_kind}`

TikTok `shop_cipher` is `accounts.map.account_ref = "$.cipher"`, which means `mcp_credentials.account_ref`.

**API routes:**
- `GET /integrations/vendor-oauth`
- `POST …/{key}/start {consent_text_version,label,tenant?}`
- `GET …/{key}/callback` (no bearer → 303 `/my-connections?vendor_connect&outcome=pending|denied|invalid_state[&state]`)
- `POST …/{key}/complete {state}`
- `POST …/{key}/static-token`
- `DELETE …/connections/{id}`
- `/admin/vendor-profiles` (GET, `PUT /{key}`, `POST /{key}/retire|restore`, `GET /{key}/versions`) — `mcp.admin`; audit `admin.vendor_profile_*`

**DB `vendor_oauth_states`:**
- columns: `state_hash` PK, `tenant_id`, `owner_sub`, `server_key`, `environment`, `redirect_uri`, `pkce`, `verifier_ref`, `label`, `consent_text_version`, `acting_tenant`, `outcome`, `created_at`, `expires_at`, `consumed_at`
- RLS
- CHECK `pkce = (verifier_ref IS NOT NULL)`

**Vault keys:**
- `api_cred:<tenant>:mcp-ext.<cred_id>:vendor_access` (= `mcp_credentials.vault_ref`)
- `…:vendor_refresh` (= `refresh_vault_ref`)
- PKCE verifier and stashed code: `api_cred:<tenant>:mcp-ext.oauth-state.<hash32>:pkce_verifier|oauth_code`, TTL 600 s
- All are bound to the worker id `system-vendor-oauth`.

**Metrics (new):**
- `agentos_mcp_external_adapter_oauth_total{vendor,op,outcome}`
- `agentos_vendor_oauth_events_total{vendor,event,outcome}`

## Tests (run for real)
- **T-8 suites**, PG :5434 `-n 0`: `test_ext_t8_oauth_adapter` 29 + `test_ext_t8_vendor_oauth_flow` 24 + `test_ext_t8_routes` 8 = **61 passed**.
- **Regression**, PG :5434: `test_mcp_*`, `test_routes_mcp*`, `test_x1*`, `test_env_*`, `test_fresh_db_migrate_pg`, `test_api_route_prefixes`, `test_error_contract_real_routes` and every `test_ext_t*` = **1295 passed, 8 skipped**.
  - `test_guard_surfaces::test_input_only_surfaces_make_no_model_call[intent]` is red. It concerns `intent/slot_model` and the EB-guard area; none of my files are involved. I did not check it against the HEAD baseline.
- **Adapter live**, connector venv (mcp 2.3.0): `servers/vendor-rest/tests` **12 passed**. This includes the new check that the hidden tools are served apart from every vendor, and the 7 servers still pass conformance `--strict`. `docker build` of the adapter succeeds, including its import gate.
- **FE**: `npm run check:fe` exit 0 (lint, tokens, tsc, e2e tsc); `npm run test` **1439 passed / 166 files**.
- **Red on revert: 9/9**:
  - owner-bound state;
  - form encoding;
  - reminder exclusion;
  - refresh-key revoke;
  - PAT rotate refusal;
  - code kept server-side;
  - opaque account_ref;
  - vendor 200 + error code;
  - PKCE verifier sent.
- **Token secrecy (R-5) tests:**
  - no token, code or verifier in any API body, the redirect Location, platform log records, `mcp_credentials`, `vendor_oauth_states`, `audit_events`, bindings or e-mail text;
  - adapter logs at DEBUG carry no token, code or app secret;
  - the hidden refresh/revoke tools take no secret as an argument;
  - no vendor catalog lists them.
- **Gates:** ruff (100) clean · `secret-scan.sh` on every file I touched: BLOCK 0 / WARN 0 · `legacy_name_gate.py` rc 0 · error-contract baseline passed · HTML balance of both guides unchanged vs HEAD.

## Verified versions (2026-10-25)
- No new dependency.
- FE: react-router-dom 6.30.6 (Context7 `/websites/reactrouter_6_30_3`: `setSearchParams(next, {replace})` is current), @tanstack/react-query 5.104.5, vitest 3.2.7 (installed).
- Adapter: mcp 2.3.0, httpx2 2.16.0 (as T-5). jsonschema 4.26.0.
- contracts: the toolchain was borrowed from the main checkout (`scripts/contracts/node_modules` symlink, removed afterwards). Two generation runs gave identical hashes. `make contracts-check` reports "drift" only because nothing is staged (no commit allowed).
- RFC 6749 §4.1.3/§10.12 and RFC 7636 S256 behaviour: covered by tests, no library involved.

## Decisions
See AD-T8-1 in the spec. Key points:
- a 4th hidden tool `oauth_authorize_url`;
- the hidden tools have their own `vendor-oauth` server;
- the callback has no bearer and only stashes the code;
- every granted account becomes one row, and reconnecting rotates that row in place;
- non-expiring tokens get the 365-day ceiling;
- the static-token route covers WhatsApp (T-1 IR-4);
- `scope_separator` is an enum because of Rust typify;
- the caller is injected and stays fail-closed until T-10.

Residual: the vendor's own redirect hop is `GET …/callback?code=…`, and ingress/uvicorn access logs record that URL. The code is single-use, expires in 10 minutes, and can only be spent by the authenticated owner.

## Integration requests
1. **T-10 (hub):**
   - Wire `vendor_oauth.set_caller_factory(lambda: vendor_oauth_ops.gateway_caller(<external gateway URL>, <admin identity token>))` in the api AND the worker.
   - For a `vendor_oauth` row, the hub sends `X-Vendor-Account = mcp_credentials.account_ref` (shop_cipher, page id, …) next to `X-Vendor-Token`.
   - The access token is read from `vault_ref` with the run's worker binding, as for a PAT.
   - Add `vendor_access`/`vendor_refresh` to the `caller_kind="mcp_external"` gate (`api_credentials`, `session_vault`). The OAuth service identity `system-vendor-oauth` must keep read access for refresh/revoke.
2. **R-4 conflict (T-3 chart + T-10, orchestrator decides):** the spec has the api call the hidden tools through the external gateway, but R-4 admits only worker pods. Option A: a NetworkPolicy + CEL rule that admits `agentos-api` ONLY to the `vendor-oauth` target with an admin audience (R-4 test row must then exempt it). Option B: run start/complete/disconnect as a short Temporal activity on the worker; the code is already in the vault, so only `complete_connect` / `disconnect` move.
3. **T-3 chart:**
   - gateway target `vendor-oauth` → adapter `/vendor-oauth/mcp`, with CEL so that only the admin client sees or calls it;
   - forward `X-Vendor-Token`;
   - adapter `--allowed-hosts` must include every token host (`profile_host_gaps` already lists `token_url_by_env` hosts);
   - adapter Secret `<key>/{app_key,app_secret[,client_id]}` for EVERY OAuth vendor (not only tiktok-shop);
   - api values: `AGENTOS_PORTAL_PUBLIC_URL` (kind: `https://agentos.test:8443`).
4. **Worker scheduling (`services/runtime/worker.py` owner):** tick `mcp_credentials_jobs.run_vendor_refresh_job(conn, vault)` every ≤ 10 minutes (lead 30 minutes), before `run_credential_expiry_job`.
5. **T-9:**
   - catalog sync must skip the `vendor-oauth` target (never a `mcp_servers` row);
   - set `zone='external'` + `token_strategy='skill_owner_secret'` + `credential_headers={"X-Vendor-Token": "secret"}` for vendor servers. `vendor_options` / `start_connect` require exactly that row.
6. **T-12:**
   - The ingress must route the public `/api/integrations/vendor-oauth/*/callback` to the api without auth; every other path keeps its auth.
   - The in-zone vendor mock must also serve the `token_url_by_env.ci` paths of zalo-oa, tiktok-ads and acme-social.
7. **T-14 ledger:**
   - `TEXTAREA_CLS` is now copied 4× in ui-v2 (P3, extract to `components/ui`);
   - the adapter OAuth path uses a marker header to form-encode under `Upstream`; lifting `form_body` into `agentos_mcp_sdk.upstream` would remove it (P3, SDK owner).
