# v3-sso-login — Stage 2 · Agent D (ui-v2) — done

> Spec `docs/specs/v3-sso-login.html` · T-4 + T-8 UI · R-2, R-4, R-8 · 2026-10-21 · not committed

## Harness map
Governance (admin UI over the platform IdP allow-list, `admin_flags.manage`) + Security
(SSO entry only through the BFF; `next` and `end_session_url` sanitized before any `assign`).

## Files
| File | Change |
|---|---|
| `services/ui-v2/src/lib/ssoApi.ts` | **new** — typed client: `publicProviders()` (`GET /bff/auth/providers`, scope session, `noAuthRedirect`), `ssoStartUrl(alias,next)`, admin `listProviders/createProvider/updateProvider` (`/bff/api/admin/sso-providers…`), `isAliasFieldError` (problem `location.field === "alias"`). Separate from `adminApi.ts` (459 LOC, budget 500). |
| `services/ui-v2/src/pages/Login.tsx` | one ghost button per provider ("Đăng nhập <label>") above the password form (kept, OQ-2); click ⇒ `window.location.assign(/bff/auth/oidc/start?idp=<alias>&next=<path>)` (commented SSO redirect, §3.7); `?error=no_tenant` ⇒ `NO_TENANT_MESSAGE`; any other `?error=` ⇒ generic message (raw code never shown). Providers load failure ⇒ no buttons, form still works. |
| `services/ui-v2/src/lib/api.ts` | `logout()` follows `end_session_url` from `POST /bff/auth/logout` (200) via `window.location.assign`; new `endSessionUrlOf()` accepts only absolute http(s). 204 ⇒ unchanged behaviour. |
| `services/ui-v2/src/components/admin/SsoProvidersPanel.tsx` | **new** — panel "Đăng nhập SSO": table (alias, label, order, enabled + badge), per-row Save (PATCH only changed fields), toggle ⇒ `PATCH {enabled}`, `source="env"` note, server errors via `adminErrorMessage`. |
| `services/ui-v2/src/components/admin/SsoProviderCreateForm.tsx` | **new** — add form; 422/409 with `field=alias` ⇒ inline error on alias (`aria-invalid`, `aria-describedby`); 503 `KEYCLOAK_UNAVAILABLE` ⇒ ErrorNote with server text. |
| `services/ui-v2/src/pages/admin/AdminSettings.tsx` | mounts `SsoProvidersPanel` under `TenantFlagsPanel` (same page, same capability gate). |
| tests | `pages/Login.test.tsx` (+7, wrapped in QueryClientProvider; first test now finds the login call by URL), `lib/apiAuth.test.ts` (+3), `components/admin/AdminSso.test.tsx` (**new**, 9). |
| `docs/guide/user-guide.html` | `#login-sso`, logout SSO note, `#admin-settings-sso`; replaced the stale "Đăng nhập bằng Microsoft" tip. |
| `docs/guide/agentops-user-guide.html` | `#s2-login-sso`, `#s7-sso` (English). |

## Contracts consumed (both sides read)
- `GET /bff/auth/providers` → `{providers:[{alias,label}]}` (s1-b; BFF agent C builds the route). UI reads `providers` only; a non-array ⇒ `[]`.
- `GET /bff/auth/oidc/start?idp=<alias>&next=<path>` — `next` sent only when it starts with `/` and not `//`.
- BFF → `/login?error=no_tenant` (agent C). Any other `error` code gets the generic text.
- `POST /bff/auth/logout` → `200 {end_session_url}` | `204` (`services/bff/src/authRoutes.ts:187-218`, read).
- Admin: `GET/POST /admin/sso-providers`, `PATCH /admin/sso-providers/{alias}`; `SsoProvider {alias,label,enabled,order,updated_by,updated_at}`, list `{providers, source:"db"|"env"}`; errors canonical problem (`detail`, `resolution.detail`, `location.field`) — read `routes_admin_sso.py` + `error_models.ErrorLocation`.

## Verification
```
npm run check:fe   → lint + fe-tokens (0 violations) + tsc + tsc e2e: OK
npx vitest run     → 72 files, 651 tests passed
secret-scan (changed ui files) → CLEAN
```
Revert check (temporary edits, restored): disabling the `end_session_url` assign ⇒ 1 red; removing the SSO buttons + `no_tenant` branch ⇒ 5 red. The admin panel tests fail without the panel (module missing).

## Not done / for S3
- No E2E on kind yet (needs BFF `/bff/auth/providers`, `idp` param and `?error=no_tenant` from agent C).
- No Playwright lane change; no tracker/TECHDEBT edit (outside this slice).
- Keycloak `post_logout_redirect_uri` target is the BFF's concern; UI only follows the URL.
