# v3-sso-login — Stage 3 (kind deploy + E2E + regression) — done

> Spec `docs/specs/v3-sso-login.html` · T-7 (kind part) + S3 E2E gate · R-2, R-3, R-4, R-5, R-8 · 2026-10-21 · **not committed**

## Harness map
Security (session stays in BFF; no-tenant ⇒ no session) + Governance (IdP allow-list owned by core,
set through the real admin API) + Validation (E2E lane `sso` through the real ingress, real Keycloak broker).

## Environment recovery (infra only, no code)
- Disk full → Docker Desktop down (fixed by orchestrator: disk freed, Docker restarted, harbor base images re-pulled).
- After the restart CoreDNS came up with the `kubernetes` plugin unsynced ("Failed to watch") ⇒ API could not
  resolve `postgres-postgresql.agentos-infra.svc.cluster.local` (healthz 503). Fixed with
  `kubectl --context kind-agentos -n kube-system rollout restart deploy/coredns` + API rollout restart.

## Deploy (all on `kind-agentos`)
| Target | Command | Result |
|---|---|---|
| api | `./scripts/deploy-fast.sh api` | ✅ `/api/healthz` ok; `/api/auth/providers` serves new route |
| bff | `./scripts/deploy-fast.sh --helm bff` (values-local OIDC + internal issuer) | ✅ after fix F-1; `/bff/auth/providers` 200 |
| ui-v2 | `./scripts/deploy-fast.sh ui-v2` | ✅ |

## Findings fixed in S3 (G4.3 order: reproduce → group → root cause → fix once → re-measure)

| # | Failure | Root (layer · file) | Why not caught before | Fix | Red-when-reverted |
|---|---|---|---|---|---|
| F-1 | BFF image build `TS6059` (also `npm run build` locally) | BFF build · `services/bff/src/authProviders.ts` imported a type from `./contracts.js`, which `tsconfig.build.json` excludes from emit | S2 ran `npm run check` (`tsc --noEmit` on the full tsconfig) + vitest, never `npm run build` | `AuthProvider` declared locally `{alias,label}`; `test/contracts.test.ts` + 2 tests: (a) no `src/*.ts` imports `./contracts.js`, (b) `AuthProvider` ⇄ core `AuthProvider` assignable both ways | (a) re-adding the import ⇒ 1 failed / 6 passed |
| F-2 | `sso` test 1: SSO buttons missing | E2E · `sso.spec.ts` `beforeAll` set the allow-list but the BFF still served its cached (≤30 s, `PROVIDERS_CACHE_TTL_MS`) previous list | Allow-list was empty in every earlier run | `beforeAll` waits (`toPass`, TTL+20 s, in-page fetch) until `/bff/auth/providers` serves the allow-list; fail-loud on timeout | first run of the lane (stale cache) was red |
| F-3 | `kb-auth` setup: strict-mode violation on `getByLabel('Tài khoản')` | E2E · `auth.setup.ts` substring label match also hit the SSO list `aria-label="Đăng nhập bằng tài khoản công ty"` once providers render | Only reachable once the allow-list is non-empty | `exact: true` on "Tài khoản"/"Mật khẩu" (auth.setup + sso.spec) | red run `20261021-134446` |
| F-4 | `sso` no-tenant + logout tests: `expect(status).not.toBe(200)` on `/bff/auth/session` | E2E assertion contradicted the BFF contract: `/auth/session` is public and returns **200 `{authenticated:false}`** (`authRoutes.ts`) | Lane never ran green past test 1 | shared `expectNoSession(page)` asserts `{status:200, body:{authenticated:false}}` | — (assertion was impossible to satisfy) |
| F-5 | admin-toggle test: `locator.uncheck: did not change its state` | E2E · toggle is server-bound (`SsoProvidersPanel`: `checked={provider.enabled}`, disabled while saving) ⇒ flips only after PATCH+refetch | same | `click()` + existing waits ("Đã lưu …" + `not.toBeChecked`) | — |
| F-6 | logout test: `page.evaluate: Execution context was destroyed` | E2E race · logout is a 5-hop chain (BFF logout → realm `agentos` logout → `idp-sim` logout → broker `logout_response` → `/login`); test read session mid-chain | same | 2nd attempt changed approach (G4.3 rule): wait for `/bff/auth/logout` response, read session on a separate probe page, then wait for broker `logout_response` + final `/login` load | 1st attempt (wait for realm logout request) red 3/3 |

No product code changed in S3 except F-1 (BFF type declaration). No thresholds lowered, no skips.

## Allow-list (R-8)
Set by the lane's `beforeAll` through the real admin API (`POST/PATCH /admin/sso-providers` as `admin.platform`).
Verified after the runs: `GET /api/auth/providers` ⇒
`{"providers":[{"alias":"frt-identity","label":"FPTShop"},{"alias":"frt-identity-lc","label":"Long Châu"}]}`.

## E2E + regression (real ingress `https://agentos.test:8443`)
- `make e2e-sso` — **10/10 × 3 consecutive runs** (`20261021-134900`, `-134958`, `-135122`).
- `make e2e-local` (all 10 lanes) — **ALL PASS**, run `tmp/e2e-local/20261021-135258-86440`, 848 s:

| Lane | Checks | | Lane | Checks |
|---|---|---|---|---|
| golden2 | 50/50 | | parity | 20/20 |
| teach_byot | 25/25 | | sso | 10/10 |
| device1 | 48/48 | | teach (real model) | 19/19 |
| device2 | 60/60 | | kb (real model) | 15/15 |
| device_recon | 25/25 | | intent_chat (real model) | PASS (410 s) |

No red ⇒ no baseline comparison needed (clean worktree `tmp/wt-ci-baseline` @ `e396bc6` was prepared, unused).

## Unit gates
- `services/bff`: `npm run build` ✅ (`dist/main.js`), `npm run check` ✅ **198** tests (11 files).
- `services/ui-v2`: `npm run check:fe` ✅ (lint + tsc + e2e tsc), vitest ✅ **651** tests (72 files).
- Test PG 5434: no contention observed (no backend pytest run in S3).

## Files changed in S3
| File | Change |
|---|---|
| `services/bff/src/authProviders.ts` | F-1 local `AuthProvider` interface, no `contracts.js` import |
| `services/bff/test/contracts.test.ts` | F-1 two guard tests |
| `services/ui-v2/e2e/sso.spec.ts` | F-2 `waitForBffAllowList`, F-3 exact label, F-4 `expectNoSession`, F-5 click, F-6 logout chain wait |
| `services/ui-v2/e2e/auth.setup.ts` | F-3 exact labels |

## Remaining for the orchestrator (not done here)
- Senior review (G8) → secret scan (G9) → commit by area → push/MR only when asked → B tries real SSO on CI.
- Sync spec §Tasks / `docs/project/tracker.md` with this evidence in the commit.
- Optional debt: `npm run build` is not in `npm run check` for the BFF, so an emit-only break (F-1) passes the
  unit gate — candidate ledger entry (P2, area `bff`).
