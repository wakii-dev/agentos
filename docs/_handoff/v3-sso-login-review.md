# v3-sso-login — Senior review, Pass 1 (2026-10-21)

> Spec `docs/specs/v3-sso-login.html` · branch `feat/v3-sso-login` (not committed) · base `origin/ci` `e396bc6`
> Rules: `.kiro/steering/rules.md` §8, with the v3 names from `CLAUDE.md`. **Verdict: READY**: 0 P0/P1 open; 2 findings patched.

## Review set and excluded files

Reviewed: the 47 SSO files in `git diff origin/ci --stat` plus the untracked SSO files (API, runtime, BFF, ui-v2, Cowork, keycloak infra, contracts, tests, guides, `Makefile` `e2e-sso`, `scripts/e2e-local.sh` lane `sso`, helm `agentos-bff` values, `scripts/backfill_chain_groups.py`).

Excluded because the owner holds them: `CLAUDE.md`, `docs/architecture/**`, `docs/presentations/**`, `.audit/**`.

**Other non-SSO leftovers in the tree (reported, not reviewed):**
| Path | Why it is not SSO |
|---|---|
| `docs/roadmap/decisions/0072-casanos-crosswalk-digital-worker.{md,html}` | ADR on the CASAN crosswalk |
| `docs/devops-deployment/ci-v3-bringup-fixes.md` | **Mixed.** Round 3 has the SSO items S-1…S-4 and also the MCP/agentgateway items M-1…M-5. |
| `docs/project/tracker.{md,html}` (+1 log line) | **Mixed.** One entry covers "CI vòng 3" (SSO + agentgateway). |

## Findings

| # | Sev | File:line | Finding | Action |
|---|---|---|---|---|
| R1 | P2 (latent P1) | `services/bff/src/oidc.ts` `safeNextPath` | `new URL()` dot-segment normalisation can CREATE `//`. For example, `/.//evil.example`, `/a/..//evil.example` and `/%2e//evil.example` each returned `//evil.example`, a protocol-relative open redirect. The routes are not exploitable today only because `oidc.start` happens to call `safeNextPath` a second time, which rejects `//`. A decode chain that is still unstable after 4 rounds also passed. | **Patched.** The normalised result now goes through the same check (`safeUnderEveryDecoding`), and a chain that is not stable after 4 rounds is refused (fail-closed). Added 5 cases to `test/sso.test.ts`; reverting the fix turns all 5 red. |
| R2 | P3 | `services/ui-v2/src/components/admin/SsoProvidersPanel.tsx:91` | An order of `1.5` enabled "Lưu", and core then answered 422, because the schema `order` is an integer. | **Patched** with `Number.isInteger`. Added 1 case to `AdminSso.test.tsx`; reverting turns it red. |
| R3 | P2 | `services/bff/src/oidc.ts` `buildLogoutUrl` → `ui-v2 api.ts logout()` | `end_session_url` carries `id_token_hint=<id_token>`. The UI now navigates to it, so the ID token (name, email, groups) lands in browser history and Keycloak access logs. This breaks BFF invariant #1 in spirit. **Mitigation:** the id_token `aud` is the client, and core verifies `aud=agentos-api`, so it cannot be replayed as a bearer. | Not patched: this is a design trade-off. Without the hint, Keycloak 26 shows a "log out?" confirmation page, and the idp-sim logout chain changes. → debt D1, for B to decide. |
| R4 | P3 | `services/bff/src/authRoutes.ts` callback no-tenant branch | The no-tenant redirect leaves the user's Keycloak/IdP session alive. Clicking SSO again signs in the same account, so the user cannot switch to a different one. | Debt D2 (already flagged as an open item in s2-c). |
| R5 | P3 | `services/bff/src/authProviders.ts` `list()` | Failures are not cached and concurrent misses are not coalesced. While core is down, every unauthenticated `GET /bff/auth/providers` makes one core call. | Debt D3. |
| R6 | P3 | `services/api/sso_idp_verify.py:54` | A synchronous `httpx.get` (up to 5 s) runs inside `async def` routes and blocks the event loop. The existing admin-users route uses the same pattern. | Debt D4. |
| R7 | P3 | `services/bff/src/authRoutes.ts` `/auth/login` | The password login still issues a session to a user with no tenant. Only the OIDC callback maps `tenant_id: null` to `/login?error=no_tenant`. | Debt D5. This is consistency, not security: every tenant-scoped route returns 403. |
| R8 | P2 | `infra/keycloak/provision_ain_realm.py` | R-6 code part: the script still manages only the v2 clients. It does not cover `agentos-bff`, `rai-cowork`, or the `identity_provider` session-note mapper. | By design for this spec (dry-run plan only) → debt D6. |
| R9 | P2 | `services/bff/package.json` | `npm run check` does not run `npm run build`, so an emit-only break like S3 F-1 passes the unit gate. | Debt D7. |

Focus areas checked with **no finding**:
- **TD-0628 tenant derivation (`auth_claims._derive_chain`).** A human's tenant comes only from exactly one `/chains/*` group. The `chain` claim counts only for a service token (`worker_id` mapper exists only on the runtime service-account clients, which have no standard flow) or a dev token (`DEV_AUTH` on and `iss=agentos-dev`). `ADMIN_EDIT` is set in the template, the seed, the script and idp-sim.
- **IdP allow-list in BFF `/auth/oidc/start`.** The check is an exact match against the core list, whose aliases are validated against the alias regex. Repeated or array `idp` → 400. Core unavailable → 503 (fail-closed).
- **`kc_idp_hint` injection.** The value is an allow-listed, URL-safe alias, and `openid-client` `buildAuthorizationUrl` encodes it. On Cowork, `require_listed` runs, then `query_pairs_mut().append_pair`.
- **`post_logout_redirect_uri`.** It comes from config only (`AGENTOS_BFF_OIDC_POST_LOGOUT_URI`), never from the request, and Keycloak checks it against the client's `post.logout.redirect.uris`.
- **Admin IdP API.**
  - Every route requires `admin_flags.manage`, so access is denied by default.
  - Create and update are audited (`admin.sso_provider.{create,update}`, with actor and before/after).
  - Pydantic validates the alias against `IDP_ALIAS_PATTERN` before it reaches `…/broker/<alias>/endpoint`. That pattern allows no `/`, `?`, `%` or `#`, and the alias must start with `[a-z0-9]`, so the path cannot be traversed. The base URL is server config, so the call is not open to SSRF.
  - A PATCH re-verifies only an alias that is already stored, and stored aliases are pattern-validated.
  - No other route writes the `__platform__/auth.sso_providers` key: tenant-flags and the analyzer are allow-listed by key.
- **Keycloak group write (`_admin_users_chain.py`).** `chain` is checked against `_allowed_chains()` before `group-by-path`. A missing group gives 409 with no user created. A failure during the join rolls the user back. The user's group list fails loud when a full page comes back.
- **`provision-idp-sim.py`.** It reuses the `provision-rai-cowork` guards (context `kind-agentos`, no `agentops`, URL in the sandbox). It also refuses to run unless the realm `frontendUrl` host is `agentos.localhost` or `agentos.test`. It contains no secrets: the broker secret is read from Keycloak and never printed, and `demo` is the whitelisted local dev credential.
- **BFF internal issuer split.**
  - `backchannelFetch` rewrites only URLs under `${issuer}/` or `${issuer}?`, so `${issuer}-evil` is not rewritten (test covers it).
  - Discovery uses `new URL(oidc.issuer)` (public). `openid-client` therefore validates the discovered metadata and the id_token `iss` against the public issuer.
  - An internal `http://` issuer requires `ALLOW_INSECURE`, otherwise startup fails loud.

## Scope

| Deliverable | Status | Evidence |
|---|---|---|
| R-1 / T-1 tenant only from group + `ADMIN_EDIT` (+ realm/seed/admin-users/backfill) | ✅ | `test_auth_chain_roles`, `test_admin_users_chain_groups` (in 101 passed); all kind lanes green (s3) |
| R-2 SSO buttons from the allow-list | ✅ | `Login.tsx` + tests; `sso` lane 10/10 |
| R-3 BFF `idp` allow-list → `kc_idp_hint`; `next` guard | ✅ | `sso.test.ts` 56 passed (R1 hardened) |
| R-4 no-tenant page + SSO logout via `end_session_url` | ✅ | BFF + UI tests; E2E logout chain (s3 F-6) |
| R-5 `/auth/me` `tenant_id`, `identity_provider`; `/auth/*` in OpenAPI; contracts-gen | ✅ | contracts-check OK on a scratch index. The BFF reads `tenant_id` (callback). The UI has no consumer of the two fields (the `SessionUser` filter drops them); the spec defines no UI use, so not added. |
| R-6 `ain-dev` client/mapper | ✅ dry-run plan (by design) | IT checklist in s2-e. The script extension is deferred (D6). |
| R-7 Cowork `kc_idp_hint` | ✅ unit level | vitest 108 and cargo 306 (s2-e). No Cowork SSO E2E on kind. |
| R-8 admin UI + DB + audit + realm check | ✅ | `test_sso_providers` 35; `AdminSso.test` 10; E2E admin toggle |
| T-5 env.ci MR (`AGENTOS_KEYCLOAK_IDP_ALIASES`) | ❌ external | DevOps S-2, after merge |
| T-7 CI part (B logs in with real SSO on `ci-agentos`) | ❌ pending | After merge + IT S-1 |

## Boundaries (both sides read, field by field)

| Contract | Producer | Consumer(s) | Result |
|---|---|---|---|
| `GET /auth/providers` | `routes_auth.auth_providers` → `{authority, providers:[{alias,label}]}` (enabled only, ordered) | BFF `providersFrom` (reads `providers` only, regex re-check) → `/bff/auth/providers` `{providers:[{alias,label}]}` → ui-v2 `ssoApi.publicProviders` (`AuthProvider{alias,label}`) | ✅ match; live probe returns the 2 providers |
| same, for Cowork | core `AuthProviders` | `ipc_auth.rs` `ProvidersPayload{providers}` (unknown top-level fields ignored, so `authority` is OK; entries `deny_unknown_fields`) | ✅ |
| `/auth/me` | `{username,email,name,roles,groups,capabilities,tenant_id:str\|null,identity_provider:str\|null}` = OpenAPI `AuthMe` (`additionalProperties:false`) | BFF `isNoTenant` (`tenant_id === null`; a missing field counts as assigned), `sessionUserFrom` (5 fields) → UI `User` | ✅. The UI does not expose the new fields (R-5 note). |
| Admin IdP API | `routes_admin_sso` `SsoProvider{alias,label,enabled,order,updated_by,updated_at}`, list `{providers,source:db\|env}`, `POST` / `PATCH {alias}` | OpenAPI `SsoProvider` / list / create / patch → generated TS + Py; ui-v2 `ssoApi.ts` hand-typed, identical names and nullability; PATCH alias `encodeURIComponent` | ✅ |
| BFF logout | `POST /bff/auth/logout` → 200 `{end_session_url}` \| 204 | ui-v2 `endSessionUrlOf` (absolute http(s) only) → `location.assign` | ✅ shape; R3 (token in URL) is debt |
| BFF `AuthProvider` ⇄ core type | `authProviders.ts` local interface | `test/contracts.test.ts` assignability both ways | ✅ |

## Freshness

| Dependency | Pinned | Latest (`npm view`, 2026-10-21) | API in use |
|---|---|---|---|
| `openid-client` | 6.8.8 | 6.8.8 | `discovery(…, {[customFetch], execute:[allowInsecureRequests]})`: Context7 `/panva/openid-client` says customFetch on DiscoveryRequestOptions "is assigned to the resolved Configuration for all future requests". `buildAuthorizationUrl` and `buildEndSessionUrl` are current, not deprecated. |
| `fastify` | 5.12.7 | 5.12.7 | — |
| `@fastify/cookie` | 11.1.3 | 11.1.3 | — |
| Keycloak `ADMIN_EDIT` | KC 26 | — | Context7 `/keycloak/keycloak` (s1-a): recommended over `ENABLED` |

## Tests (this pass)

| Suite | Result |
|---|---|
| pytest PG `127.0.0.1:5434/agentos`, `-n 0`: sso_providers, auth_chain_roles, ws_auth_client_roles, provision_keycloak_user_profile, admin_users, admin_users_chain_groups | **101 passed** |
| pytest same DSN: `test_auth*`, `test_endpoint_auth*`, `test_error_contract*`, `test_error_registry*`, `test_admin_tenant_flags*`, `test_guard_surfaces*` | **252 passed** |
| `services/bff`: `npm run check` / `npm run build` | **203 passed** (11 files) / OK |
| `services/ui-v2`: `npm run check:fe` / `npm run test` | OK / **652 passed** (72 files) |
| `make contracts-check` | Fails against the real index only because `contracts/generated` is unstaged (expected). **OK** against a scratch `GIT_INDEX_FILE` with `contracts/` staged; the real index is untouched. |
| `./scripts/deploy-fast.sh bff ui-v2` (kind-agentos), then `make e2e-sso` | **10/10 PASS** (`tmp/e2e-local/20261021-141431-32994`) |

The API was not redeployed (no API code changed in this pass).

## Files changed in this pass
- `services/bff/src/oidc.ts`: R1 (`safeNextPath`, plus `safeUnderEveryDecoding` and `MAX_DECODE_ROUNDS`)
- `services/bff/test/sso.test.ts`: R1, +5 cases
- `services/ui-v2/src/components/admin/SsoProvidersPanel.tsx`: R2
- `services/ui-v2/src/components/admin/AdminSso.test.tsx`: R2, +1 case
- `docs/specs/v3-sso-login.html`: Reviewer Log Pass 1 (appended)
- `docs/_handoff/v3-sso-login-review.md`: this file

## Debt list for the ledger (not written by the reviewer)

| # | Sev | Area | Description | Proposed fix |
|---|---|---|---|---|
| D1 | P2 | bff + ui | RP-initiated logout puts `id_token_hint` (the full ID token) in a browser-visible URL | B decides: (a) keep, and document the residual risk in an ADR; (b) drop the hint and send `client_id`, accepting the Keycloak confirmation page; (c) back-channel logout from the BFF, then redirect only to the IdP logout |
| D2 | P3 | bff | No-tenant SSO user keeps the Keycloak/IdP session, so they cannot switch account | On the no-tenant redirect, offer an "use another account" link that goes through the end-session URL (needs the id_token from the callback) |
| D3 | P3 | bff | `createProvidersSource`: no negative cache and no single-flight, so a core outage amplifies unauthenticated traffic | Coalesce in-flight requests and add a short negative cache (for example 2 s) |
| D4 | P3 | api | `sso_idp_verify` uses synchronous httpx inside an async route (and so does `routes_admin_users`) | `httpx.AsyncClient` or `run_in_threadpool` |
| D5 | P3 | bff | Password login creates a session for a user with no tenant; only the OIDC callback maps `tenant_id:null` | Apply `isNoTenant` in `/auth/login` too (return 403 `no_tenant`) |
| D6 | P2 | infra/keycloak | `provision_ain_realm.py` does not manage `agentos-bff`, `rai-cowork`, or the `identity_provider` / groups-full-path mappers (spec R-6 code part) | Extend the desired state and `--dry-run`, then IT runs it |
| D7 | P2 | bff | `npm run check` does not include `npm run build` (S3 F-1 passed the gate) | Add `build` (or `tsc -p tsconfig.build.json --noEmit`) to `check` |
| D8 | P3 | docs | The user guides have no lines for the Cowork SSO buttons (s2-e) | Add them to `user-guide.html` and `agentops-user-guide.html` |
| D9 | P3 | infra | Size baseline ceilings for `apps/cowork/src-tauri/src/ipc.rs` (601→537) and `lib.rs` (520→507) can be ratcheted down | Lower them in `scripts/.code-health-size-baseline.tsv` |

## Sync needed in the commit (rules §1.10)
- Spec §Tasks still shows ⬜ for T-1…T-8. Mark them with the evidence above (T-5 and T-7 CI stay open).
- `TECHDEBT.md` TD-0628 is still `Open`. It should become `Done (<commit>)`; the tests are listed in s1-a.
- Stage `contracts/openapi` together with `contracts/generated`, or `make contracts-check` fails.
