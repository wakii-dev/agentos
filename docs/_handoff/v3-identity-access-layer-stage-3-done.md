# v3-identity-access-layer — stage 3 (T-6a, R-6a "Kind lanes") — 2026-10-22

Local kind `kind-agentos`, real ingress `https://agentos.test:8443` (Chromium pins the host via
`--host-resolver-rules`; curl via `--resolve`; /etc/hosts untouched). Kind mutex held 11:46 → 12:44,
released.

**Verdict: R-6a cases 1, 2, 3, 4, 6 are green ×3. Case 5 is RED ×3. It is a genuine product gap,
reproduced and root-caused below, and NOT patched (design decision needed, see OPEN-1).**

## 1. Deploy + migration evidence
- `./scripts/deploy-fast.sh api bff ui-v2` → `all done in 450s` (api built 379s; bff, ui-v2 rolled).
  Note: running it with `DOCKER_CONFIG=<harbor-cfg>` fails ("buildx component is missing", because the
  override hides `~/.docker/cli-plugins`), so the build ran without the override. No Harbor pull was needed.
- New code is in the pods: ui-v2 bundle contains `no-permission-capability`; bff `dist/` has `logoutRoute.js`
  and `oidc.js`/`metrics.js` with the back-channel logout.
- Migration (api init container `migrate-db`):
  `rbac_implicit_converge: added implicit baseline role(s) to 3 never-edited permission row(s)` →
  `migrate: OK`. DB check (in-pod psycopg) of `rbac_permissions`, `tenant.member` present:
  intent.confirm ✔, intent.route ✔, kb.read ✔, kb.admin ✘, rbac.admin ✘ (all `updated_by='seed'`).
- **Environment drift found + fixed (not code):** the live `agentos-api` Deployment came from helm rev 35
  (06:19, another branch, older chart). It had no `AGENTOS_BFF_INTERNAL_TOKEN`, so core `/internal/bff/login/check`
  returned 401 and the BFF refused every password login with 503 (fail-closed, TD-0801). The first e2e-sso
  run failed in kb-auth for this reason. Fix: `FAST_NO_BUILD=1 ./scripts/deploy-fast.sh --helm api` from this
  branch's chart.
  ⚠ The first `--helm` run (rev 36) was made from the worktree, which has no gitignored `secret.yaml`, so 6
  secrets were dropped (vault key, Keycloak admin client secret, …). The symptoms were POST /runs 500
  (Fernet key) and /admin/users 503, and they caused the first e2e-local-quick reds (see §5). I re-ran the
  upgrade with the main checkout's `secret.yaml` (copied in temporarily and removed afterwards; it is gitignored).
  Rev 37 has all 7 secret keys plus the BFF token (len 48). **Lesson for later stages:** run `--helm` from a
  checkout that has `infra/helm/<svc>/secret.yaml`.

## 2. idp-sim provisioner (`provision-idp-sim.py --apply`)
`add user sim.newhire (tenantid=…f501)`, users synced, idps synced, `verify OK — 2 idp(s), 4 sim user(s)`.
Every lane run after that prints `reset v3 user sim.newhire (brokered copy via frt-identity — fresh on next SSO)`.

## 3. Realm provisioner on kind (stage-1 T-2 commands; outputs in scratchpad prov-{plan,apply1,apply2}.txt, no secrets)
| run | summary |
|---|---|
| `--plan` | 29 create, 0 update, 37 ok, 0 failed |
| `--apply` #1 | 29 create, 0 update, 37 ok, 0 failed · `verify OK — all 66 item(s) = ok` |
| `--apply` #2 | **0 create, 0 update, 66 ok**, 0 failed · `verify OK` |

The creates were: the 26 `agentos-api` client roles, the `identity-provider` mapper on rai-cowork, and agentos-admin
SA `view-clients` + `query-clients`. This matches the stage-1 prediction. agentos-bff was all `= ok`.
The only secret mention is the line `note: KC_AGENTOS_ADMIN_SECRET unset -> … left unchanged`.

## 4. `make e2e-sso` ×3 (lane `sso`, 16 tests incl. kb-auth setup)
| run | log | result |
|---|---|---|
| 1 | tmp/e2e-local/20261022-120643-24400 | 15 passed, 1 failed (case 5) |
| 2 | tmp/e2e-local/20261022-120950-25295 | 15 passed, 1 failed (case 5) |
| 3 | tmp/e2e-local/20261022-121256-26363 | 15 passed, 1 failed (case 5) |
All three fail at the same URL, `/auth/realms/agentos/broker/frt-identity/endpoint` (HTTP 400).

Case status:
1. ✅ sim.newhire: `findUser` = null before SSO (fresh). After SSO the user is created after t0, `groups=["/chains/fptshop"]`,
   realm app roles `[]`, agentos-api client roles `[]`. `/auth/me` gives tenant fptshop, roles ∋ tenant.member,
   capabilities ∋ kb.read, ∌ kb.admin. `/kb-chat` ICT question gets an answer with "1 ngày" and cites QĐ-ICT-01.
2. ✅ sim.nounit gets "Tài khoản chưa được gán đơn vị" and no session (existing test).
3. ✅ `/kb-admin` and `/admin/rbac` show the no-permission frame (exact message; capability kb.admin / rbac.admin).
   `GET /kb/collections` and `GET /admin/policies` (in-page fetch via BFF) return 403 `{code:PERMISSION_DENIED, permission, status:403}`.
4. ✅ Keycloak admin API shows 1 session for sim.newhire, then 0 after SSO logout. A follow-up SSO as sim.fptshop
   gives `/auth/me.username = sim.fptshop`, and the sidebar shows its name.
5. ❌ see OPEN-1.
6. ✅ Password login as `hr.approver` (seeded realm user, used by the kb-admin lane): its stale sessions are ended
   first, then 1 session, logout returns 204, then 0 sessions.

kb.spec "test 7" (now asserts the no-permission frame) was run alone on kind: 4 passed (incl. kb-auth).

### OPEN-1 (P1, needs B decision): switching user while a Keycloak SSO session is still alive
- Repro (case 5): SSO as sim.fptshop. Clear ONLY the BFF cookies (agentos.test). KEYCLOAK_IDENTITY on
  agentos.localhost stays. SSO through the same IdP as sim.longchau. `prompt=login` is forwarded to the IdP,
  which shows "Please re-authenticate" with A locked; Keycloak's own "Restart login" switches the account.
  Then the agentos broker endpoint returns **400 "You are already authenticated as different user
  'sim.fptshop' in this session. Please sign out first."** (body read from the Playwright trace).
- Root cause (layer = Keycloak session handling at the BFF ↔ Keycloak boundary, R-4/T-4): Keycloak 26
  `AuthenticationProcessor.attachSession` finds the existing user session bound to the browser's root auth
  session (cookie on the Keycloak host). Its user differs from the brokered user, so it throws
  `DIFFERENT_USER_AUTHENTICATED`, also under `prompt=login` (Context7 `/keycloak/keycloak` source).
  T-4's `prompt=login` forces re-authentication but does not end the old SSO session. The BFF cannot clear
  cookies on the Keycloak host, and once its own session is gone it no longer has the refresh token to end the
  Keycloak session back-channel.
- Why tests missed it earlier: there was no lane for an account switch without a logout. The normal Portal
  logout path (case 4) is green.
- Real-world trigger: the BFF session ends without a logout (idle expiry or cookie loss) while the Keycloak SSO
  session lives on, and then a different person signs in on the same browser.
- Fix candidates (architecture choice, not done here): (a) when the BFF session expires or is evicted,
  end the Keycloak session back-channel with the stored refresh token (covers expiry, not manual cookie loss);
  (b) `/oidc/start` goes through Keycloak front-channel logout first (KC 26 shows a confirmation page without
  id_token_hint); (c) align or shorten the realm SSO idle timeout to the BFF session lifetime; (d) a
  Keycloak-side custom authenticator. The test stays as the acceptance gate (not loosened, not skipped). It was
  moved last in the serial file so case 6 still runs.

## 5. `make e2e-local-quick` + baseline
- Run A (12:16, `tmp/e2e-local/20261022-121612-27415`): 7/9 red. Cause: the self-inflicted secret loss of
  helm rev 36 (§1): POST /runs 500 Fernet, /admin/users 503. Not a code regression. Discarded after the fix.
- **Run B (12:32, `tmp/e2e-local/20261022-123228-50059`) after restoring secrets:**

| lane | result |
|---|---|
| golden2 | PASS 49/49 |
| teach_byot | PASS 25/25 |
| device1 | PASS 48/48 (red O-2d/O-6a/O-8k in the 10-21 baselines, now green) |
| device2 | PASS 60/60 |
| device_recon | PASS 26/26 |
| parity | PASS 20/20 |
| sso | FAIL 15/16 — case 5 = OPEN-1 (new test; the 13 pre-existing sso tests all pass) |
| mcp_admin | PASS 6/6 |
| mcp_onboarding | FAIL 49/50 — `G-1 golden · steps: notify_0 <missing>` |

Baseline comparison: `mcp_onboarding` G-1 fails identically in wt-teach runs 20261022-064242, -110444 and -112623
(other branch, before this deploy). The lane files and the notify runtime are untouched by this branch (git status).
It is not auth/RBAC. ⇒ **No net-new red besides OPEN-1.** Earlier baselines (wt-login 20261021-205328, wt-mcp
20261021-163156) had more reds (device1, golden2) than run B.

## 6. `scripts/sso-smoke.sh https://agentos.test:8443 --idp frt-identity --insecure`
Run with a throw-away scratchpad curl shim that adds `--resolve agentos.test|agentos.localhost:8443:127.0.0.1`
(the shim was deleted afterwards):
```
IDP              HOP            URL (host+path)                                                         STATUS LOCATION HOST
frt-identity     bff-start      agentos.test:8443/bff/auth/oidc/start                                   302    agentos.localhost:8443
frt-identity     keycloak-auth  agentos.localhost:8443/auth/realms/agentos/protocol/openid-connect/auth 303    agentos.localhost:8443
frt-identity     broker         agentos.localhost:8443/auth/realms/agentos/broker/frt-identity/login    303    agentos.localhost:8443
frt-identity     idp-login      agentos.localhost:8443/auth/realms/idp-sim/protocol/openid-connect/auth 200    -
OK   [frt-identity] reached the IdP login page
sso-smoke: all chains OK
```

## 7. Source edits (all in my list; NO stage-1/2 source edited)
- `infra/keycloak/provision-idp-sim.py` (440 LOC):
  - Adds user `sim.newhire` (tenant fptshop, no roles).
  - Adds `FRESH_USERS`. `--apply` deletes the v3 realm's brokered copy of a fresh user, but ONLY when that copy is
    linked only to this lane's sim aliases; otherwise it fails loud. `verify` asserts that no v3 user has its
    username or e-mail, so first-broker-login creates it (no auto-link).
  - lastName = username suffix, so the Portal display names are distinct ("Sim newhire" vs "Sim fptshop").
    Before, both showed "Sim fptshop" and case 4 could not tell the users apart.
  - ruff clean. There is no unit test file for this dev provisioner; it is proven on kind (§2, §4).
- `scripts/e2e-local.sh` `lane_sso`: after the two provisioners it opens its own port-forward to `svc/keycloak`
  (free port, killed on lane exit) and passes `E2E_KC_ADMIN_URL` + `E2E_KC_ADMIN_PASSWORD` (Secret
  `keycloak/admin-password`) to Playwright as env only, never printed or put on argv. `bash -n` and shellcheck are clean.
- NEW `services/ui-v2/e2e/helpers/kcAdmin.ts`: read-only Keycloak admin helpers (sessions, user, groups,
  effective realm/client roles), plus `endAllSessions` for the seed user in case 6. Loopback URL only, fails loud
  when env is missing, and never echoes the token body.
- `services/ui-v2/e2e/sso.spec.ts` (+3 tests, cases 1/3/4, 6, 5; `passwordLogin` takes a user; AuthMe type +roles/capabilities/name).
- `services/ui-v2/e2e/kb.spec.ts`: only test 7 changed, now asserting the no-permission frame (stage-2 replacement).
- `npm run check:e2e` (tsc) is clean.

## TD candidates (orchestrator assigns IDs)
- P1 auth: OPEN-1 (above).
- P3 infra: `deploy-fast.sh --helm` from a worktree silently drops secrets when `secret.yaml` is absent (it only
  carries forward `AGENTOS_DB_URL`). It should fail loud or carry all keys forward.
- P3 infra: `deploy-fast.sh` with a `DOCKER_CONFIG` override loses the buildx plugin. Document it, or set
  `DOCKER_CONFIG` only for `docker login`/pull.

## T-4b (case 5 fix)

Closes OPEN-1. Harness component: Security/Governance (BFF ↔ Keycloak session lifecycle). Root fix per the
orchestrator decision: the BFF owns the Keycloak session lifecycle of the browser it serves.

### Files
- `services/bff/src/idpSessionLedger.ts` (NEW, 264 LOC) — `IdpSessionLedger` (memory + redis, same pattern as
  `session.ts`; redis reuses the session store's client, key `agentos:bff:idp:<id>`), record
  `{refreshToken, idToken?, loginAt}`, TTL = `idpSsoSessionMaxSeconds` counted from `loginAt`.
  `endBrowserIdpSessions` (ledger record + live BFF session, tokens de-duplicated → `endSessionBackchannel`,
  then delete record(s), destroy BFF session, clear ledger cookie), `recordIdpSession`, `forgetIdpSession`,
  and `endIdpSession` (shared outcome→metric/log, moved from logoutRoute).
- `session.ts` — `SessionStore.idpLedger`; `BffSession.idpLedgerId?`; `newSession` takes it.
- `cookies.ts` — ledger cookie: `__Secure-agentos_idp_session` (plain name without host prefix), HttpOnly,
  signed, SameSite=Lax, Secure per config, `Path=<publicBasePath>/auth`, `Max-Age=idpSsoSessionMaxSeconds`.
  `__Secure-` because `__Host-` requires `Path=/`.
- `authRoutes.ts` (484 LOC) — `/auth/oidc/start` (after idp allow-list check) and the password login
  (after the throttle gate, before the grant) call `endBrowserIdpSessions(…, 'account_switch')`;
  `issueSession` records the ledger when tokens came from the BFF OIDC client (not the core-ROPC path).
- `logoutRoute.ts` — session path: `forgetIdpSession` (oidc stays front-channel, no back-channel; password
  back-channel via `endIdpSession(…, 'logout')`); no-session path: `endBrowserIdpSessions(…, 'logout')`.
- `refresh.ts` — `syncIdpLedger`: refresh that rotates the refresh token updates the record (TTL still from
  login time).
- `config.ts` (494 LOC) — `idpSsoSessionMaxSeconds`, env `AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS`,
  default 36000 (Keycloak default SSO Session Max). `metrics.ts` — `agentos_bff_idp_logout_total` gains label
  `reason` ∈ `logout | account_switch`.
- `infra/helm/agentos-bff/values.yaml` — documents `AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS: "36000"`
  (equals the code default; no secret).
- Tests: `test/idpSessionLedger.test.ts` (NEW, 16), `test/helpers.ts`, `test/proxy.test.ts` (fake store
  gains `idpLedger`), `test/passwordLogin.test.ts` (metric lookup also matches `reason="logout"`).
- `services/ui-v2/e2e/sso.spec.ts` case 5 — see "Test change" below.
- Spec: D-4 bullet added, Autonomous Decision T-4b, Reviewer Log Pass 2, §Tasks T-4 evidence.

### Contract / shape
- No new endpoint, no redirect URI change, no Keycloak config change. New cookie on `/bff/auth/*` only;
  no token in any response/log (only result/status/oauthError codes).
- Failures (Keycloak non-2xx/timeout, store errors) are logged and metered
  (`idp_logout_total{result,reason}`, `session_total{event="store_error"}`), never block login/logout.

### Tests (real output)
- `cd services/bff && npm run check` → tsc OK, eslint OK, vitest **14 files, 256 passed**; `npm run build` exit 0.
- Red-when-reverted: removing the `/oidc/start` cleanup call + `syncIdpLedger` ⇒ **6 failed / 10 passed** in
  `idpSessionLedger.test.ts` (start-with-record, session-cookie-only, idle-expired session, back-channel failure,
  live-session, refresh rotation). Restored ⇒ 16/16.
- `services/ui-v2`: `npm run check:e2e` OK, eslint on `e2e/sso.spec.ts` OK.
- `scripts/secret-scan.sh` on all changed files: BLOCK=0, WARN=1 (pre-existing `refresh_token` body line in refresh.ts).

### Kind (mutex held 13:21–13:39, `--context kind-agentos` only)
- `./scripts/deploy-fast.sh bff` (default path, no `--helm`). New dist has `idpSessionLedger.js`.
- **Environment drift found:** api and ui-v2 pods had been redeployed from another branch (api without
  `tenant.member` in `auth_claims.py`; ui-v2 bundle without `no-permission-capability`) ⇒ first run 13/14 + 2
  did not run (the `sim.newhire` case red: `roles` lacked `tenant.member`). Fixed by
  `./scripts/deploy-fast.sh api` and `./scripts/deploy-fast.sh ui-v2` from this worktree (default path;
  `AGENTOS_BFF_INTERNAL_TOKEN` still set on api). Other agents sharing kind should redeploy their branch.
- Run with the OLD case 5 after the fix (`tmp/e2e-local/20261022-132849-79396`): 15/16, case 5 red at the broker
  endpoint, as expected (it wiped every `agentos.test` cookie, including the ledger cookie).

### Test change (case 5) — why it was wrong, not loosened
Case 5's own comment says "chỉ bỏ phiên BFF". It cleared every cookie of `agentos.test`, which models "wipe
all site data for the Portal host", not "BFF session ended without logout". When a BFF session ends (idle /
absolute expiry, browser closed) the non-persistent session + CSRF cookies go away and persistent ones stay.
The case now clears only `(__Host-)agentos_(session|csrf)` and ADDS assertions: the session cookie is gone,
`__Secure-agentos_idp_session` is still present, `KEYCLOAK_IDENTITY` is still present. Every original assertion
(B ends in the Portal, no Keycloak error page, no `DIFFERENT_USER_AUTHENTICATED`) is unchanged.
Residual (recorded in spec Pass 2): a wipe of the Portal host's site data leaves the BFF nothing to act on.

### `make e2e-sso` summary
| run | log | result |
|---|---|---|
| 1 | `tmp/e2e-local/20261022-133226-80602` | PASS 16/16 (157 s) |
| 2 | `tmp/e2e-local/20261022-133503-81437` | PASS 16/16 (131 s) |
| 3 | `tmp/e2e-local/20261022-133714-82154` | PASS 16/16 (132 s) |

BFF `/metrics` after the runs: `agentos_bff_idp_logout_total{result="ended",reason="account_switch"} 3`
(one per case-5 run), `{result="ended",reason="logout"} 4`; 0 "back-channel logout Keycloak thất bại" log lines.

### Autonomous decisions (also in spec §Design 5)
- Ledger lives inside `SessionStore` (same backend + client), not a new store/client.
- `__Secure-` prefix + `Path=/bff/auth` for the ledger cookie; signed like the session cookie.
- On SSO logout the record is only deleted (front-channel ends the Keycloak session); case 4 unchanged.
- At callback an older ledger id in the cookie is deleted without back-channel (same browser ⇒ same/ended
  Keycloak session).
- Config is env/chart-seeded infra config; the BFF has no Portal admin UI (memory rule "admin UI for config"
  does not apply to this infra value). It must be ≥ the realm SSO Session Max.
- Accepted trade-off: a cross-site top-level link to `/bff/auth/oidc/start` forces re-login (low-severity
  logout CSRF; Lax cookies are not sent on cross-site POST).

### Tech-debt candidates (orchestrator assigns IDs)
- P3 infra: shared kind cluster gets api/ui-v2 redeployed from other branches between lanes; lanes should
  assert the deployed build matches the branch (e.g. image label = git sha) before running.

## Rerun after senior review (orchestrator, 2026-10-22 14:04–14:13)
Review Pass 3 patched BFF login-refused session end + ioredis log redaction (server.ts) ⇒ lane rerun under the kind mutex:
`./scripts/deploy-fast.sh api bff ui-v2` OK → `make e2e-sso` ×3: **16/16, 16/16, 16/16** (tmp/e2e-local/20261022-140529-58871, -140827-60855, -141039-62401). Lock released.
