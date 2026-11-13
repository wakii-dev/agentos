# v3-sso-login — Stage 2 · Agent C (BFF) — done

> Spec `docs/specs/v3-sso-login.html` · T-3 · R-3, R-4 + public providers route · 2026-10-21 · not committed

## Harness map
Security (token stays in BFF; `next` open-redirect guard) + Governance (IdP allow-list read from the
core, one source of truth — OQ-3; no second env in `services/bff/src/config.ts`).

## Files
| File | Change |
|---|---|
| `services/bff/src/authProviders.ts` | **new** — `createProvidersSource(core)` (reads core `/auth/providers` via `coreClient`, validates shape + alias pattern, cache `PROVIDERS_CACHE_TTL_MS = 30 s`, failures not cached), `registerProvidersRoute` |
| `services/bff/src/authRoutes.ts` | `/auth/oidc/start` takes `idp` (allow-list) + hardened `next`; callback maps no-tenant ⇒ redirect; `NO_TENANT_REDIRECT` exported |
| `services/bff/src/oidc.ts` | `safeNextPath` hardened (decode loop, control chars, backslash, `URL` origin check, ≤2048 chars); `OidcService.start(next, {idpHint})` ⇒ `kc_idp_hint` |
| `services/bff/src/server.ts` | builds the providers source (only when OIDC is configured) |
| `services/bff/test/sso.test.ts` | **new**, 49 tests |

No new env. TTL is a module constant (no config flag was asked for).

## Routes for the UI (public path = `/bff` + route)

### `GET /bff/auth/providers` — public, no session, no CSRF
- 200 `{"providers":[{"alias":"frt-identity","label":"FPTShop"}, …]}` — enabled only, core order. `authority` is **not** forwarded. `cache-control: no-store`.
- 200 `{"providers":[]}` when the BFF has no OIDC config (core not called — buttons would 404).
- 503 `{"error":"providers_unavailable"}` — core unreachable, non-2xx, or bad shape. Never an empty list on failure.

### `GET /bff/auth/oidc/start?idp=<alias>&next=<path>` — browser navigation (not fetch)
- `idp` optional. Absent ⇒ plain Keycloak login (no hint, no core call).
- `idp` in allow-list ⇒ 302 to Keycloak with `kc_idp_hint=<alias>` (+ PKCE).
- `idp` unknown / disabled / empty / repeated ⇒ 400 `{"error":"invalid_request","reason":"unknown_idp"}`.
- Allow-list unavailable ⇒ 503 `{"error":"providers_unavailable"}`.
- `next`: same-origin relative path only. Absolute URL, `//`, backslash, control chars (incl. tab), encoded variants (`/%2F%2F…`, `/%5C…`, `%09`, double-encoded), malformed `%` ⇒ silently `/`. Valid paths are normalised (`/a/../b` ⇒ `/b`); query/hash kept. URL-encode `next` when building the link.
- 503 `{"error":"oidc_unavailable"}` — Keycloak discovery failed (unchanged).

### `GET /bff/auth/callback`
- `/auth/me` 200 with `tenant_id: null`, **or** 403 `NO_TENANT` (legacy `{detail:{error}}` or problem `{code}`) ⇒ **302 `/login?error=no_tenant`**. **No session cookie set.** Metric `agentos_bff_auth_rejections_total{reason="no_tenant"}` (alias rejects: `reason="unknown_idp"`).
- Assigned user ⇒ session cookie + 302 to `next` (unchanged).
- Core unreachable / 5xx / any other non-OK ⇒ still 502 `{"error":"core_error","reason":"profile_unavailable"}`.
- 400 reasons unchanged: `oidc_tx_missing|oidc_tx_corrupt|oidc_tx_expired`, `oidc_exchange_failed`.

### `POST /bff/auth/logout` (unchanged code, now tested)
- OIDC session ⇒ 200 `{"end_session_url": "…/protocol/openid-connect/logout?…"}` with `post_logout_redirect_uri` (= `AGENTOS_BFF_OIDC_POST_LOGOUT_URI`, when set) and `id_token_hint`. Password session ⇒ 204. UI must `window.location.assign(end_session_url)`.

Matches `v3-sso-login-s2-d.md` (UI uses `?error=no_tenant`, `idp`, `next`).

## Tests
```
cd services/bff && npm run check   → tsc ok · eslint ok · 11 files, 193 passed (49 new)
```
Revert check (temporary edits, restored, diff-verified): `kc_idp_hint` line ⇒ 1 red · decode loop ⇒ 7 red ·
allow-list check ⇒ 6 red · no-tenant branch ⇒ 3 red · providers non-2xx → `[]` ⇒ 3 red.
`kc_idp_hint` + end-session are asserted on URLs built by the real `openid-client` (discovery via stubbed `fetch`).

## Open items
- E2E on kind (S3): providers route through ingress, `idp` redirect, no-tenant page.
- No-tenant user keeps their Keycloak SSO session (BFF has no session to end). Clicking SSO again
  logs back in as the same account; switching accounts needs a Keycloak logout. Decide in S3/review
  whether the no-tenant page should offer an IdP logout link (not built — out of scope).
- `tenant_id` field **absent** (older core) is treated as assigned; only explicit `null` redirects.
