# v3-sso-session-reuse-fix — handoff (CI bug "SSO reuses the test-account session")

> Branch `fix/v3-sso-session-reuse` (cut from `origin/ci` 77d9319) · worktree `tmp/wt-iam` · **not committed**
> Spec: [`v3-identity-access-layer.html`](../specs/v3-identity-access-layer.html) — Changelog 2026-10-22, D-4 amendment,
> Autonomous Decisions T-4c, §Tasks T-4 (T-4c evidence), Reviewer Log **Pass 4**. Owner: KhoiPD (`KhoiPD@fpt.com`).

## 1. Root cause (summary of the root-cause report, rules §13.3 steps 1–3)

Repro on kind (Keycloak 26.3.3, local user `hr.lead`, SSO target `sim.fptshop` via `frt-identity`):

| Var | Prior KC session in the browser | Before this fix |
|---|---|---|
| V1–V5 | created by the BFF (KC form via `/oidc/start`, ROPC, logout variants, IdP switch) | ✅ ledger T-4b ends it |
| **V1b** | created by a **non-BFF client** (account console — same class as `rai-cowork` in the system browser) | ❌ stuck on KC page "already authenticated as different user" |
| **V1c** | created by the BFF, but the Portal host's cookies (incl. ledger cookie) were wiped | ❌ same error page |
| **H1 probe** | as V1b, authorize URL **without** `prompt=login` | ❌ silent login as `hr.lead` in 1.7 s, `kc_idp_hint` ignored = the CI evidence row for row |

- **Group A (reported symptom, silent reuse):** Keycloak `CookieAuthenticator` succeeds on `KEYCLOAK_IDENTITY` before
  `IdentityProviderAuthenticator` unless the request carries an effective `prompt=login` (pre-!16 BFF on CI = H1, or a customised
  ain-dev flow = H2). The BFF accepted any code reaching `/auth/callback` without comparing the identity to the IdP it asked for.
- **Group B (still open after !16):** `AuthenticationProcessor.attachSession` binds the browser's user session (by `AUTH_SESSION_ID`)
  and throws `DIFFERENT_USER_AUTHENTICATED`; the T-4b ledger only knows sessions the BFF created *and* whose ledger cookie still exists.
  D-4's premise "the BFF owns the browser's Keycloak session lifecycle" is false in the shared `ain-dev` realm (Cowork, account console,
  other apps).
- **Why not caught:** every lane created KC sessions only through the BFF; no lane asserted "returned identity = requested IdP"; the
  "site data wiped" residual of Pass 2 was treated as an edge case.

## 2. Design (BFF only, generic for any session origin, no realm change, no new env flag)

**A. Session probe before SSO** — `/bff/auth/oidc/start?idp=<alias>` (after the T-4b ledger cleanup) redirects to the KC authorize
endpoint with `prompt=none`, **no** `kc_idp_hint`, same client, same redirect URI `/bff/auth/callback`, own PKCE (+state rule as
before), tx cookie (signed) `phase:"probe"`, `idp:<alias>`.
Callback, probe phase:
- `code` ⇒ exchange, then end that user session back-channel with the fresh refresh token (`endIdpSession`, `reason="sso_probe"`).
  **Never** a BFF session, never `/auth/me`, never audit/login-check.
- `login_required` / `interaction_required` / `consent_required` / `account_selection_required` ⇒ nothing to clean.
- exchange error / other KC error / no code ⇒ log (error code only, no tokens) + metric, continue.
- then the real SSO: `kc_idp_hint` + `prompt=login`, fresh PKCE, `phase:"sso"`; the new tx cookie overwrites the probe's.

Composition with T-4b: the ledger runs first; a session it ended makes the probe see `login_required` ⇒ no second back-channel call
(kind metrics: `account_switch` 2, `sso_probe` 4 over two runs; never both for the same session).

**B. Callback verification (defence in depth)** — phase `sso` with an `idp`: compare `/auth/me.identity_provider` (session-note claim of
the access token; core verified the signature) with the requested alias:
- different ⇒ no session, end that KC session (`reason="sso_mismatch"`), then **retry exactly once** from the probe step (same IdP +
  `next`; marker `retried:true` only in the signed tx cookie, never on the URL; metric `result="mismatch_retry"`). Second mismatch ⇒
  fail-closed 302 `/login?error=sso_identity_mismatch`
  (ui-v2 `ssoErrorMessage` → "Trình duyệt đang giữ phiên đăng nhập của một tài khoản khác. Phiên đó đã được đóng — bấm lại …").
- absent ⇒ allow + warn + `sso_guard_total{stage="verify",result="idp_unverified"}` (Autonomous Decision T-4c; TD-1014 to flip to
  fail-closed once IA-1 is confirmed on ain-dev).
- `phase` only comes from the **signed** tx cookie: missing/forged ⇒ 400 as before. A tx without `phase` (in flight across a deploy)
  takes the `sso` path without verification.

Autonomous decisions (also in spec §Design 5, T-4c): identity source = core `/auth/me` (mapper is access-token-only, so ID-token
`claims()` would never see it); absent claim allowed + metered; no env flag; probe only when `idp` is given; OIDC routes moved to
`oidcRoutes.ts` (authRoutes 492 → 359 LOC).

## 3. Files

| File | Change |
|---|---|
| `services/bff/src/ssoProbe.ts` | **new** — tx cookie helpers (`readOidcTx` validates shape + `phase`), `settleProbe`, `verifyBrokeredIdentity`, `ProfileResult`, `identityProviderFrom`, `SSO_IDENTITY_MISMATCH_REDIRECT` |
| `services/bff/src/oidcRoutes.ts` | **new** — `/auth/oidc/start` + `/auth/callback` (moved from `authRoutes.ts`), probe + verify wiring; `NO_TENANT_REDIRECT` lives here (re-exported by `authRoutes.ts`) |
| `services/bff/src/oidc.ts` | `OidcTransaction.phase/idp`; `OidcStartOptions.probe` ⇒ `prompt=none`, no hint |
| `services/bff/src/authRoutes.ts` | routes moved out; `fetchProfile` returns `identityProvider` |
| `services/bff/src/metrics.ts` | `agentos_bff_sso_guard_total{stage,result}`; `IdpLogoutReason` += `sso_probe`, `sso_mismatch` |
| `services/bff/test/ssoProbe.test.ts` | **new** — 18 tests (incl. single retry + stateful "Keycloak reuses the cookie" fixture) |
| `services/bff/test-kc/kc-version-matrix.sh` | **new** — manual Keycloak version matrix (throwaway containers, generated creds, never printed) |
| `services/ui-v2/src/pages/Login.tsx` (+ `.test.tsx`) | `SSO_IDENTITY_MISMATCH_MESSAGE` for `?error=sso_identity_mismatch` + test |
| `services/ui-v2/e2e/sso.spec.ts` | 2 lane cases (below); existing cases untouched. `helpers/kcAdmin.ts` unchanged (existing helpers sufficed) |
| `docs/specs/v3-identity-access-layer.html` | Changelog, D-4 amendment, Autonomous Decisions T-4c, T-4 evidence, Reviewer Log Pass 4 |
| `docs/devops-deployment/identity-access-runbook.md` | §0 row + **IA-5** (what changed, ain-dev checks, metric table, smoke note) |
| `docs/techdebt/TECHDEBT.md` | TD-1014, TD-1015 |
| `docs/project/tracker.md` (+ regenerated `tracker.html`) | row 1d + log line |

Boundary contracts: tx cookie (BFF↔BFF, signed, `+phase/+idp`, backward compatible) · `/auth/me.identity_provider` (core↔BFF, existing
field) · `/login?error=sso_identity_mismatch` (BFF↔ui-v2, new code + FE test) · `scripts/sso-smoke.sh` (uses a cookie jar ⇒ still walks the
chain; +2 hops named `keycloak-auth`, checked by hand on kind: 6 hops to the idp-sim login page, no KC error page).

## 4. Tests (real numbers)

- BFF `npm run check` (tsc + eslint + vitest): **15 files / 277 passed**; `npm run build` exit 0.
- `test/ssoProbe.test.ts` 18 tests; mutation check (each reverted alone, file restored after):

  | Mutation | Red tests |
  |---|---|
  | start without `probe:true` | 12 |
  | callback probe branch removed | 11 |
  | no back-channel on probe code | 1 |
  | probe metric removed | 6 |
  | mismatch ignored | 1 |
  | absent claim counted as `verified` | 2 |
  | no retry on first mismatch | 2 |
  | retry unbounded (ignore `retried`) | 1 |
  | start without probe (incl. cookie-reuse fixture) | 14 (18-test file) |
- ui-v2 `npm run check:fe` exit 0; `npm run test` **110 files / 1052 passed** (`Login.test.tsx` 22, +1).
- `scripts/secret-scan.sh <changed files>`: BLOCK=0 WARN=0 → CLEAN.

## 5. Kind E2E

**Final (2nd lock, 19:18–19:27):** the shared kind api had been redeployed healthy by another branch, and bff/ui-v2 overwritten by it.
Deployed **api from a detached worktree at `origin/ci` 574bac9** (this branch has no api change; seed passed: `Seeded 15 workers`),
then `bff ui-v2` from this worktree (verified `/oidc/start?idp=` → `prompt=none`). Temporary worktree removed afterwards.

| Run | Result | Run dir |
|---|---|---|
| `make e2e-sso` #1 | **PASS 18/18** | `tmp/e2e-local/20261022-192014-83540` |
| `make e2e-sso` #2 | **PASS 18/18** | `tmp/e2e-local/20261022-192234-84022` |
| `make e2e-sso` #3 | **PASS 18/18** | `tmp/e2e-local/20261022-192446-98284` |
| red-check (1st lock) | BFF deployed with probe disabled ⇒ case 7 ✘, case 8 ✘ (stuck at `/broker/frt-identity/endpoint`) | `tmp/e2e-local/sso-session-reuse/sso-d4{,b}-mutant.log` |

Earlier (1st lock) the official lane was red only on R-6a `sim.newhire` (`capabilities` without `kb.read`) and the other 17 were
green ×3 with `--grep-invert` (`tmp/e2e-local/sso-session-reuse/sso-manual-{1,2,3}.log`). **Proved environmental (TD-1016):** the
shared DB had been migrated by `origin/ci` 574bac9 (commit 5e7b661, `tenant_id_not_blank`: `workers.tenant_id` DROP DEFAULT,
TD-1207); api images from branches cut before it (this one @77d9319, and another branch's) carry the old `scripts/seed_db.py`
(INSERT workers without `tenant_id`) ⇒ init `seed_db` fails `null value in column "tenant_id" of relation "workers"`, the rollout
sticks and an older pod of another branch keeps serving. `origin/ci` code alone does not hit it (seed OK above), and with that api
the `sim.newhire` case is green. Action for the orchestrator: **rebase this branch on `ci` before merge** (no conflict expected: no
api files touched).

New lane cases: **(7)** `hr.lead` logs in to the agentos **account console** (non-BFF client, no ledger cookie) → SSO `sim.fptshop`
⇒ Portal = `sim.fptshop` with `identity_provider=frt-identity`, ≥1 `prompt=none` probe seen, no KC error page, `hr.lead` KC sessions = 0.
**(8)** `/bff/auth/oidc/start` without idp → KC form `hr.operator` → Portal; then **all** Portal-host cookies cleared (ledger lost) →
SSO `sim.fptshop` ⇒ same assertions, `hr.operator` sessions = 0. Existing case 5 (ledger) unchanged and green: ledger ends the
session (`account_switch`), the probe then sees `login_required`.

## 5b. Keycloak version matrix (outside kind) — `services/bff/test-kc/kc-version-matrix.sh`

Throwaway `start-dev` containers `iam-kc24` / `iam-kc26` (random 127.0.0.1 port, removed by the script's trap; nothing pruned).
Realm `a` (local user alice, client `app`, identity_provider mapper, OIDC IdP `sim` with IdP config `prompt=login`) → realm `b` (bob).

| Scenario | 24.0.5 | 26.3.3 |
|---|---|---|
| ctl — no session → `prompt=login`+hint | broker ⇒ code bob, `idp=sim` | same |
| ii0 — alice session → hint, **no prompt** | **silent code alice, no idp, no broker** | same |
| ii — alice session → `prompt=login`+hint | broker ⇒ **400 `different_user_authenticated`** | same |
| iii-a — alice session → `prompt=none` | silent code alice | same |
| iii-b — POST logout(refresh_token) | 204 | 204 |
| iii-c — then `prompt=login`+hint | broker ⇒ code bob, `idp=sim` | same |

**The coordinator's KC-24 hypothesis did not reproduce** with the standard flow: 24.0.5 behaves like 26.3.3; silent reuse happens
only when the request carries no `prompt`. Variables not yet in the matrix: ain-dev's `auto-link` first-broker-login and its real IdP
config. The fix does not depend on the cause: the stateful fixture test (KC returns the local user's code on *every* request while
the session lives) shows the local user is never issued a session and `/auth/me` is never called with its token.
Residual risk (for TD-1014): probe could not end the foreign session (`exchange_failed` / back-channel error) **and** KC reuses the
cookie **and** `agentos-bff` lacks the `identity-provider` mapper ⇒ absent claim is allowed. Option once IA-1 is confirmed: treat an
absent claim as untrusted whenever the probe of the same tx was not clean (carry `probeClean` in the signed tx).

## 6. Metrics (BFF pod after the three `make e2e-sso` runs)

```
agentos_bff_sso_guard_total{stage="probe",result="no_session"} 30
agentos_bff_sso_guard_total{stage="probe",result="session_ended"} 6      # cases 7 + 8, ×3 runs
agentos_bff_sso_guard_total{stage="verify",result="verified"} 30
agentos_bff_idp_logout_total{result="ended",reason="sso_probe"} 6
agentos_bff_idp_logout_total{result="ended",reason="account_switch"} 3  # case 5 via ledger, no double end
```
`mismatch` / `mismatch_retry` / `idp_unverified` / `exchange_failed` / `idp_error` = 0 on kind (kind's `agentos-bff` has the mapper).

## 7. What the coordinator must check on ain-dev (read-only)

0. ain-dev facts already confirmed by the coordinator: KC 24.0.5, standard browser flow, no override on `agentos-bff`, IdPs `auto-link` + `prompt=login`, CI BFF on !16.
1. **Mapper:** Clients → `agentos-bff` → Client scopes / Mappers has **`identity-provider`** (User Session Note `identity_provider` →
   claim `identity_provider`, access token ON). Missing ⇒ verification only meters `idp_unverified` (IA-1 adds it; TD-1014).
2. **Browser flow binding:** Authentication → flow bound as *Browser flow* is the standard `browser` (Cookie / Identity Provider
   Redirector / Forms ALTERNATIVE, no custom authenticator).
3. **Client flow override:** Clients → `agentos-bff` → Advanced → *Authentication flow overrides* → Browser flow empty or standard.
4. `agentos-bff` *Consent required* OFF (else probes return `consent_required` and cannot clean).
5. After deploy to CI: `agentos_bff_sso_guard_total{stage="verify",result="idp_unverified"}` must stay 0;
   `{stage="probe",result="session_ended"}` > 0 means the old bug path was hit and neutralised.
6. Also still open from the root-cause report: CI BFF image at the 15:59–17:00 window (H1 vs H2).

## 7b. Senior review Pass 5 (2026-10-22)

0 P0–P1. Patched: probe metric now `end_failed` (not `session_ended`) when the back-channel logout fails —
`endIdpSession` returns `true` only on `ended` (+1 test, red when reverted); `kc-version-matrix.sh` refuses to run
when a same-name container already exists instead of `docker rm -f` on it; TD-1015 closed (VN/EN guides).
New debt TD-1018 (P2, B decision): the probe also logs out the same person's Cowork session in a shared browser.
BFF `npm run check` 15 files / 278 passed + build 0; ui-v2 check:fe 0, 1052 passed; secret-scan CLEAN. Login flow
unchanged ⇒ no kind lane rerun needed for this pass.

## 8. Not done / debt

- Senior review (§8) + commit: orchestrator.
- TD-1014 (P2): absent `identity_provider` → fail-closed after IA-1. TD-1015 (P3): user guides (VN/EN) don't mention the new SSO
  error sentence (files outside this slice).
- TD-1016 (P2): shared kind DB vs branches cut before 5e7b661 (rebase before deploying api). TD-1017 (P1): Keycloak version skew
  ain-dev 24.0.5 vs kind 26.3.3 — the test env must match the prod/CI Keycloak version.
- Root cause on CI still open (H1/H2 ruled out by coordinator facts; KC-24 hypothesis not reproduced). The fix covers it either way.
