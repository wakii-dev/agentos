# v3-login-single-client — handoff (2026-10-21)

> Spec: `docs/specs/v3-sso-login.html` T-9 (Changelog + §Design "Autonomous Decisions" AD-T9-1…3).
> Branch `fix/v3-login-single-client` (worktree `tmp/wt-login`, cut from `origin/ci` `aa9f6bb`). **Not committed, not deployed.**

## Bug
CI realm `ain-dev` has no `agentos-web`. Core ROPC hard-coded `KEYCLOAK_WEB_CLIENT = "agentos-web"`, so Keycloak answered `401 invalid_client`. Core turned every non-200 into 401, and the UI showed "Sai tài khoản hoặc mật khẩu", which was silent-wrong.
Second latent bug found in the same place: the BFF refreshed **SSO** sessions through core `/auth/refresh` with `agentos-web`. Those tokens were issued to `agentos-bff`, so the first renewal would fail with `invalid_grant`.

## Fix (B decision: one client, `agentos-bff`)
| Layer | File | Change |
|---|---|---|
| BFF | `services/bff/src/oidc.ts` | `OidcService.passwordGrant` (`genericGrantRequest(config,'password',…)`) and `.refresh` (`refreshTokenGrant`). `classifyGrantError` maps `invalid_grant` to `rejected`, any other OAuth code to `misconfigured`, and anything without a code to `unavailable`. |
| BFF | `services/bff/src/authRoutes.ts` | `/auth/login` uses the OIDC client when it is configured. Otherwise it uses core (dev auth). Shared `fetchProfile` and `issueSession` serve both password login and the callback. Responses: 403 `no_tenant` (TD-0633 Done), 503 `login_misconfigured`, 503 `idp_unavailable`. A core 503 `login_misconfigured` is passed through. |
| BFF | `refresh.ts`, `authenticate.ts`, `server.ts` | Refresh goes through `oidc.refresh` when it is configured (same client for both session kinds). If the client is misconfigured, the session is kept (503) and the error is logged at ERROR. |
| core | `services/api/config_infra.py` | `get_keycloak_ropc_client_id()` reads env `AGENTOS_KEYCLOAK_ROPC_CLIENT_ID` (default `agentos-web`). |
| core | `services/api/auth_keycloak.py` | Only `invalid_grant` maps to 401. Any other OAuth code returns 503 `{"error":"login_misconfigured"}` and logs at ERROR (client id and code only, never the form). A 5xx with no code returns 503 "keycloak unreachable". |
| UI | `services/ui-v2/src/pages/Login.tsx` | 503 `login_misconfigured` shows "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống." 403 `no_tenant` shows the no-tenant message. Guides VN/EN updated. |
| docs | spec T-9, `ci-v3-bringup-fixes.md` S-1b, TECHDEBT (TD-0633 Done, TD-0800 new), bff `values*.yaml` comments | — |

Core `/auth/login` and `/auth/refresh` are **kept**. They still have non-BFF callers: seed, `scripts/e2e/*`, k6, `kb_golden_run`, `smoke-prod.sh`, the Cowork dev login, and pytest dev-auth tests. `/auth/login` is not part of the OpenAPI contract, so the contract is unchanged.

## Contract (BFF `POST /auth/login`)
| Status | Body | Meaning |
|---|---|---|
| 200 | `{user}` + cookies | ok |
| 400 | `{error:'invalid_request'}` | empty field |
| 401 | `{error:'invalid_credentials'}` | Keycloak `invalid_grant` only |
| 403 | `{error:'no_tenant'}` | `/auth/me` returned `tenant_id: null` (OIDC path) |
| 403 | `{error:'forbidden', reason}` | Origin check (unchanged) |
| 502 | `{error:'core_error', …}` | `/auth/me` failed |
| 503 | `{error:'login_misconfigured'}` | client/grant refused (BFF or core) |
| 503 | `{error:'idp_unavailable' \| 'core_unavailable'}` | infra |

## Verified (commands run in the worktree)
- `cd services/bff && npm run check && npm run build`: 214 tests pass (11 new in `test/passwordLogin.test.ts`), build OK. Red-when-reverted: disabling the OIDC login branch fails 9/11 tests; disabling the OIDC refresh branch fails 2/11.
- `cd services/ui-v2 && npm run check:fe && npm run test`: OK, 654 tests pass (2 new).
- `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos .venv/bin/python -m pytest services/tests/test_auth_keycloak_errors.py services/tests/test_auth_refresh.py services/tests/test_auth_login_throttle.py services/tests/test_auth.py -n 0 -p no:randomly`: 28 passed (7 new).
- `make contracts-check`: OK. `ruff check` on the changed Python files: clean.

## E2E on kind — original commands (superseded by "Results" below)
At the time kind kept `agentos-web`; it now uses `agentos-bff` (see Results). Commands:
```bash
./scripts/deploy-fast.sh api bff ui-v2
curl -sk --resolve agentos.test:8443:127.0.0.1 -X POST https://agentos.test:8443/bff/auth/login \
  -H 'content-type: application/json' -H 'origin: https://agentos.test:8443' \
  -d '{"username":"finance.lead","password":"<seed pw>"}' -i | head -20      # 200 + cookies
# wrong password ⇒ 401 invalid_credentials
kubectl --context kind-agentos logs -n agentos deploy/agentos-bff | grep -i "login_misconfigured\|password grant"
make e2e-local-quick            # parity etc. log in by password through auth.setup.ts
cd services/ui-v2 && npx playwright test --project=sso   # SSO lane (refresh now via openid-client)
```
Optional refresh check: keep a session open for more than 5 minutes (the token lifetime), then `GET /bff/auth/session` should return `authenticated:true` and the BFF log should show `refreshed`.

## CI (after merge)
IT: enable **Direct access grants** on `agentos-bff` (`ci-v3-bringup-fixes.md` S-1b). No `agentos-web` client and no env change are needed for the Portal. Set `AGENTOS_KEYCLOAK_ROPC_CLIENT_ID` on `agentos-api` only if scripts or k6 must log in through core on CI. Until IT enables the grant, the login page shows the "Cấu hình đăng nhập chưa đúng" message instead of "sai mật khẩu".

## Open
- Senior review (rules §8) not run yet.
- TD-0800: Done (see Results).

## Results — kind E2E, review, ledger (2026-10-21, appended)

### Kind now uses the confidential `agentos-bff` (TD-0800 Done)
- `infra/keycloak/agentos-realm.template.json`: new client `agentos-bff` (confidential, standard flow + Direct access grants, redirect `${WEB_ORIGIN}/bff/auth/callback`, same mappers as `agentos-web`, no secret in the file).
- `infra/keycloak/provision-bff-client.py` (new, local-only, guards reused from `provision-rai-cowork.py`): upserts the client from the template, generates `AGENTOS_BFF_OIDC_CLIENT_SECRET` into Secret `agentos-bff-secret` via stdin when missing (never printed, BFF restarted), aligns Keycloak's secret, sets **local access-token TTL = 90 s** (`access.token.lifespan`, provisioner only, not in the template), then verifies: BFF env = `agentos-bff` + a real password grant returns `expires_in=90`. Wired into `install-all.sh` step 10d and lane `sso`.
- `infra/helm/agentos-bff/templates/secret.yaml` now tracked (`.gitignore` `!infra/helm/*/templates/secret.yaml`) and keeps live keys across `helm upgrade` (verified: key survived `deploy-fast.sh --helm bff`).
- `values-local.yaml`: `AGENTOS_BFF_OIDC_CLIENT_ID=agentos-bff`.

### New E2E checks (`services/ui-v2/e2e/sso.spec.ts`, lane `sso`)
1. Password login through `agentos-bff` → Portal, `/auth/me` = finance.lead.
2. BFF 503 `login_misconfigured` → "Cấu hình đăng nhập chưa đúng — liên hệ quản trị hệ thống.", no "Sai tài khoản" (route stub at the BFF↔UI boundary; real 503 paths in `passwordLogin.test.ts` + `test_auth_keycloak_errors.py`).
3. Session still works after the 90 s TTL (`/auth/me` 200 + session authenticated). BFF metric `agentos_bff_session_total{event="refreshed"}` 2, no `refresh_failed`.

### Lane results (kind, branch images api/bff/ui-v2)
| Lane | Result |
|---|---|
| sso (`make e2e-sso`) | 13/13 ×3 (incl. after review patches) |
| parity | 20/20 ×2 |
| teach_byot | 25/25 |
| device_recon | 25/25 |
| device2 | 60/60 (first run failed: `esbuild` missing in the worktree; fixed by `npm ci` in `apps/cowork-extension`) |
| teach · kb · intent_chat | 19/19 · 15/15 · PASS |
| golden2 | 48/50: the 2 red checks count MCP servers (3 vs 2) because a disabled `e2e-probe` row from another branch is in the kind DB. Login steps pass. Not caused by this branch. |
| device1 | 29/35, **also 29/35 with api built from `origin/ci` aa9f6bb** (and worker/edge-gateway from ci) ⇒ pre-existing, TD-0803 |

Curl: `POST /bff/auth/login` good password 200, wrong password 401 `invalid_credentials`.

### Senior review (Pass 2, spec Reviewer Log)
Patched: P2 `server_error`/`temporarily_unavailable` → `idp_unavailable` (BFF) / "keycloak unreachable" (core); P3 keep refreshed `id_token`; P1-preexisting `.gitignore` swallowed the chart secret template; P3 provisioner non-JSON error body. Red-when-reverted shown for each. After patches: BFF 218, ui-v2 654, pytest auth 31, ruff clean, contracts-check OK.
Open for B: **TD-0801 (P1)** — with OIDC configured, password login skips the core per-username throttle and login audit row. CI doc S-1c asks IT to confirm Keycloak Brute Force Detection + login events on `ain-dev`.

### Ledger
Renumbered this branch's row TD-0639 → **TD-0800** (collision with another branch). New: TD-0801 (P1), TD-0802 (P2 edge-gateway secret template untracked), TD-0803 (P2 device1 red on baseline).

### Deploy note
Password sessions created before the deploy were issued to `agentos-web`; their first refresh via `agentos-bff` fails once (`invalid_grant`) and the user logs in again.

## TD-0801 — core throttle + audit for the BFF password path (2026-10-22, appended)
B decision (2026-10-21): core stays the authority. Spec AD-T9-4.
- core: `services/api/routes_auth_internal.py` — `POST /internal/bff/login/check` (`routes_auth.throttle_login`, same bucket as `/auth/login`; 200 `{allowed:true}` or 429 + `Retry-After`) and `POST /internal/bff/login/audit` (`routes_auth.record_login`: `login` / `login_failed` + `client_ip`, `user_agent`, closed-enum `reason`; store fault ⇒ 500). Door `auth_internal.verify_bff_token` (`AGENTOS_BFF_INTERNAL_TOKEN`, fail closed). Mounted via `routes_internal.router` (`app.py` at 500 LOC).
- BFF: `src/loginGuard.ts`; `authRoutes.ts::passwordLoginViaOidc` checks before the grant and audits every outcome; core unreachable / token missing / audit of a success not written ⇒ 503 `login_guard_unavailable`; 429 `rate_limited` + `Retry-After`. `proxy.ts` `DENIED_CORE_PATHS` += both paths. Missing token does NOT block boot (SSO unaffected), logs ERROR.
- infra: bff chart generates + keeps `AGENTOS_BFF_INTERNAL_TOKEN` in `agentos-bff-secret`; api deployment reads it via `secretKeyRef` (optional); `agentos-api` `ingress-internal-deny.yaml` ⇒ 403 on `/api/internal/bff/*`.
- UI: 429 ⇒ "Đăng nhập sai quá nhiều lần. Đợi khoảng một phút rồi thử lại." (guides VN/EN).
- Verified: pytest guard 10 (+ auth suites 64) on 5434; bff 229; ui-v2 655 + check:fe; red-when-reverted both sides. Kind: token digests equal in api/bff pods; `/api/internal/bff/login/check` 403 (also case/trailing-slash variants); `/bff/api/internal/bff/login/check` 404; 10×401 then 429 `retry-after: 25`; audit 10 `login_failed` + `login` rows; `make e2e-sso` 13/13 (first run failed only because another session had redeployed an older ui-v2; redeployed this branch's ui-v2 ⇒ green).
- CI action: provision `AGENTOS_BFF_INTERNAL_TOKEN` (same value) for `agentos-bff` and `agentos-api` (env.ci / ExternalSecret). Until then password login on CI answers 503 (fail-closed); SSO keeps working.
