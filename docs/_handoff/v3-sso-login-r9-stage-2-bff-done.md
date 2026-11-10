# v3-sso-login R-9 (#1885) — stage 2 (BFF) done: cookie `tenantId`

Spec: `docs/specs/v3-sso-login.html` (R-9, T-10). Reads: `v3-sso-login-r9-stage-1-done.md`. Branch `feat/1885-sso-tenant-cookie`.

## Files changed (only `services/bff/` + `infra/helm/agentos-bff/`)
- `services/bff/src/authProviders.ts` — `providersFrom` now returns `ProviderCatalog {providers, tenantHints: Map<alias,code>}`;
  `ProvidersSource.list()` returns the catalog (same 30 s cache, same single core call). `tenant_hints` validated:
  object (not array/null), every key ∈ listed aliases, every value matches `^[A-Za-z0-9-]{1,64}$` — any bad entry ⇒
  `core_shape_invalid` (503 `providers_unavailable`). Public `GET /auth/providers` response unchanged (`{providers:[{alias,label}]}`).
- `services/bff/src/ssoTenantCookie.ts` (new, 61 LOC) — `applySsoTenantCookie(reply, hint, {config, metrics, log})`:
  hint+domain ⇒ `setCookie('tenantId', hint, {domain, path:'/', maxAge:86400, httpOnly:true, secure:true, sameSite:'lax'})` + `set`;
  hint+no domain ⇒ log ERROR + `unconfigured`, returns `'unconfigured'`; no hint+domain ⇒ `clearCookie('tenantId', {domain, path:'/'})` + `cleared`;
  neither ⇒ no-op.
- `services/bff/src/oidcRoutes.ts` — `/auth/oidc/start?idp=`: after the allow-list check (same `providers.list()` result),
  calls the helper BEFORE `endBrowserIdpSessions`/redirect; `'unconfigured'` ⇒ 503 `{error:'sso_tenant_cookie_unconfigured'}`,
  no Location, no tx cookie, no OIDC start. Requests without `idp` untouched.
- `services/bff/src/config.ts` — `BffConfig.ssoTenantCookieDomain: string | undefined` from `AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN`
  (499 LOC, under the 500 budget).
- `services/bff/src/configParse.ts` — `parseCookieDomain` (pattern `^\.[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$`;
  invalid ⇒ `problems` ⇒ boot fails, message names the variable only).
- `services/bff/src/metrics.ts` — `agentos_bff_sso_tenant_cookie_total{outcome="set|cleared|unconfigured"}` (`ssoTenantCookieTotal`).
- `services/bff/test/ssoTenantCookie.test.ts` (new, 15 tests), `services/bff/test/config.test.ts` (+14 cases), `services/bff/test/helpers.ts`
  (`testConfig` gains `ssoTenantCookieDomain: undefined`).
- `infra/helm/agentos-bff/values.yaml` — documented `AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN: ""` (empty = unset, `configParse.read` trims "" to undefined).
- `infra/helm/agentos-bff/values-dev-eks.yaml` — `env.AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN: ".frt.vn"`. `helm template` with
  values-local + values-dev-eks: 22 env keys before and after (map merge), domain renders `.frt.vn`; base renders `""`.

## Contract consumed (core → BFF)
`GET /auth/providers` → `{authority, providers:[{alias,label}], tenant_hints:{<alias>:<code>}}` — field `tenant_hints` (snake_case),
root level, matches `contracts/generated/ts/openapi.ts` `AuthProviders.tenant_hints: {[key]: TenantHint}` and
`services/api/routes_auth.py::auth_providers`.

## Tests
- Before: 283 passed (15 files). After: **311 passed (16 files)**. `npm run check` exit 0 (tsc + eslint + vitest).
- Mutation check (each fix reverted ⇒ red): no pattern check (3 red) · no alias-membership check (1) · missing key ⇒ invalid (1) ·
  `secure:'auto'` (1) · no clearCookie (2) · host-only fallback instead of 503 (1) · loose domain regex (9) · public route leaks hints (1).
- Secret scan on new/changed files: CLEAN.

## Autonomous decisions
1. **Core without `tenant_hints` key ⇒ `{}`** (rolling deploy: new BFF in front of an old core). Present-but-malformed (null, array,
   bad code, unknown alias) still fails loud as `core_shape_invalid`.
2. `ProvidersSource.list()` returns a `ProviderCatalog` (providers + hints from one parse) instead of adding a second method, so the
   allow-list check and the cookie decision share one cached read by construction.
3. `parseCookieDomain` lives in `configParse.ts` (generic parsers), not `config.ts`, to keep `config.ts` under 500 LOC.
4. `Secure` is always set (not `cookieSecure:'auto'`), per the owner's decision; the company IdP pages are HTTPS only.

## Not done here
No E2E on EKS (needs deploy + an IdP with `tenant_hint` set via admin). Spec §Tasks not edited (the orchestrator owns it).

## Follow-up #1902 (2026-11-06) — domain cố định `.frt.vn`

B chốt bỏ `AGENTOS_BFF_SSO_TENANT_COOKIE_DOMAIN` (env.ci của agentos-bff không truy cập được). Đã gỡ:
`BffConfig.ssoTenantCookieDomain`, `configParse.parseCookieDomain`, nhánh 503 `sso_tenant_cookie_unconfigured`,
outcome metric `unconfigured`, key trong `values.yaml` / `values-dev-eks.yaml`. Hằng số mới
`SSO_TENANT_COOKIE_DOMAIN = '.frt.vn'` (`ssoTenantCookie.ts`); `applySsoTenantCookie(reply, hint, {metrics})` trả `void`.
`npm run check` (bff): 16 file / 296 test xanh. Các mục phía trên nói về env/503 là lịch sử trước #1902.
