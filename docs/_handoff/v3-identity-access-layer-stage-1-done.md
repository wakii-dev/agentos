# v3-identity-access-layer — stage 1 done (2026-10-22)

Orchestrator gate (re-run by command): pytest PG 5434 -n 0 on T-1/T-2/T-3 + test_rbac*/test_auth*/authz/skills/converge = **315 passed**; full T-1 set incl. migration tests = 629 passed (agent); ruff clean; BFF `npm run check` 240 passed + build OK.

---
# Stage 1 — T-1 (R-1, D-1..D-3) tenant.member baseline — notes

## Contract (landed first)
- `services.api.auth.IMPLICIT_ROLES == frozenset({"tenant.member"})` (defined in `auth_claims`, re-exported from `auth` so there is no import cycle; it is the same object). `"tenant.member" in VALID_ROLES` (`VALID_ROLES = {...} | IMPLICIT_ROLES`, 27 roles). Also `auth.TENANT_MEMBER_ROLE`.
- Realm/provisioner role list = `sorted(VALID_ROLES - IMPLICIT_ROLES)` (26).

## Files changed
- services/api/auth_claims.py: `TENANT_MEMBER_ROLE`, `IMPLICIT_ROLES`; `_extract_roles` drops implicit roles from every claim source; new `_derive_baseline_roles(claims, kind)` (human + exactly 1 `_chain_groups` ⇒ tenant.member, else ()); Counter `agentos_auth_baseline_role_total{outcome=granted|no_chain|multi_chain|service}`.
- services/api/auth.py: re-export; `principal_from_claims` appends the baseline after `_extract_roles` (de-duplicated).
- services/api/permissions.py: `_ALL_ROLES = VALID_ROLES − IMPLICIT_ROLES`; `_BASELINE_ROLES = _ALL_ROLES + tenant.member` for kb.read, intent.route, intent.confirm (both intent ids exist); `_assert_defaults_valid` checks against `_ALL_ROLES` and rejects an implicit role on an admin_floor default.
- services/runtime/rbac_permissions_store.py: `_open_to_all_roles()` (valid − implicit) used by `get_roles` + `list_permissions`; `_implicit_on_admin_floor` is a generic admin-floor rule: `_validate_write` raises RbacValidationError (the route returns 422), and `_sanitise_override` drops an implicit role from a hand-written admin-floor row.
- services/api/legacy_role_map.py: `"tenant.member": None`, meaning covered with no (domain, skill_type) scope. The map type became `tuple|None`, and `_assert_map_valid` skips None.
- **services/api/authz_evaluator.py (NOT in my list; reason below):** `_parameterized_allow` treats IMPLICIT_ROLES like the global admin and allows exactly when the matrix names the role. This is +5 lines. Without it, every member decision would be a legacy-allow / parameterized-deny shadow discrepancy, and `test_authz_evaluator::test_single_role_principals_never_mismatch` would go red. Loosening that test is forbidden (§13.3), and no other T-x owns this file.
- Tests: test_tenant_member_baseline.py (new, 25 tests); test_rbac_open_to_all.py (+4 "member ∉ open_to_all" cases, expectations moved to VALID−IMPLICIT); test_rbac_matrix.py (expected defaults, +2 tests: implicit role on an admin_floor default fails boot, PUT on every admin-class permission ⇒ 422); test_auth_chain_roles.py (+4); test_rbac_role_reconciliation.py (realm == VALID−IMPLICIT, +implicit-absent test).
- Existing tests edited because of the new role: test_authz_evaluator.py (the map-vocabulary test skips None entries) and test_skills_routes.py (3× `tuple(sorted(VALID_ROLES))` → `perms._ALL_ROLES`).

## Test results (PG 5434, -n 0)
- Gate set (test_rbac*, test_auth*, the VALID_ROLES greppers, kb_routes, intent_routes, chat_gateway_routes, new file): **584 passed, 3 failed**.
- Clean baseline (detached worktree at HEAD, same set without the new file): **552 passed, 0 failed**. The worktree has been removed.
- The 3 failures are all new tests and share one cause: `intent.route` / `intent.confirm` are not granted to tenant.member on an UPGRADED DB (see OPEN-1). No existing test regressed.
- Red-when-reverted, checked by mutation (failing count; baseline 3): no strip 9, over-grant (_ALL_ROLES/open_to_all) 13, no admin-floor guard 5, no derivation 7, no evaluator change 5, kb.read without member 5.
- ruff clean; lint-guardrails clean on the touched files (fixed a "agents" legacy-name hit in a comment); all files are under budget (store 493, auth 436).

## OPEN-1 (P1, blocks R-1 on CI): stale seed rows
`rbac_permissions._seed` uses ON CONFLICT DO NOTHING, so existing DBs (CI, and the reused test template) keep the old `_ALL_ROLES` rows for intent.route/intent.confirm, without tenant.member. `get_roles` prefers the DB row, so a member is denied. kb.read only heals because `_kb_rbac_converge` lifts never-edited `kb.%` seed rows.
Fix needed in a migration file (outside my list): converge never-edited (`updated_by='seed'`) rows. Recommended version is additive only: add every IMPLICIT role that the code default grants to rows that lack it. Append history the way `_kb_rbac_converge` does, run idempotently from `_steps_platform` / `migrations.apply`, and leave admin edits untouched.

## Other notes (for the orchestrator / ledger)
- routes_admin_users.py accepts any role in VALID_ROLES ⇒ IAM could "assign" tenant.member in Keycloak (it is stripped, so harmless but confusing). Should reject IMPLICIT_ROLES (P3).
- routes_workers_admin owner_role accepts tenant.member (P3).
- The `/admin/roles` picker lists tenant.member, which is intended (the matrix needs it).

## Autonomous decisions
- IMPLICIT_ROLES lives in auth_claims and is re-exported by auth (no cycle).
- The metric lives in auth_claims (no new module).
- The admin-floor ban is generic (any implicit role × any admin_floor permission), and it is applied at write, at resolution, and at boot.
- Context7: no new dependency (prometheus_client, PyJWT already used).

## Update — OPEN-1 resolved (orchestrator approved the scope extension)
- NEW services/runtime/migrations/rbac_implicit_converge.py: the baseline set is read from code (the permissions whose default names an IMPLICIT role, i.e. kb.read, intent.route, intent.confirm). Only rows with `updated_by='seed'` are touched, the change is additive (missing implicit roles are appended), each change writes one history row with the store's version arithmetic, and a re-run does nothing.
- Registered in services/runtime/migrations/__init__.py (import plus a call right after `_apply_rbac_permissions_postgres`; 462 LOC).
- NEW services/tests/test_tenant_member_converge.py (6 tests): targets read from code; fresh DB is a no-op; old seed rows are converged with audit, and a second run is a no-op; an admin-edited row is untouched; non-baseline rows never gain the role; full `migrations.apply` run twice converges and is idempotent. The full-migration test goes red when the registration is removed.
- Re-run (PG 5434, -n 0) of everything from before plus test_migration_apply_once / test_migration_registry_split / test_migrate_entrypoint: **629 passed, 0 failed**. The 3 earlier failures pass now, because the template was re-migrated through the converge, which is the same upgrade path CI takes.
- ruff and guardrails are clean.
- The authz_evaluator.py edit was accepted by the orchestrator.

---
# v3-identity-access-layer — Stage 1 · T-2 (R-2 / D-5, closes TD-0634 code part)

## Files changed
- `infra/keycloak/provision_ain_realm.py` (rewritten in place, 440 LOC ≤ 500) — CLI, `KC` Admin-REST client + reporter, legacy clients/roles/groups/mappers/admin-SA steps, `verify`.
- `infra/keycloak/_ain_realm_desired.py` (NEW, 222 LOC) — v3 desired state (agentos-bff, rai-cowork, role source) + generic reconcile steps (`client_changes`, `reconcile_mappers`, `reconcile_scopes`, `reconcile_client`).
- `services/tests/test_provision_ain_realm.py` (extended, 402 LOC) — contract tests + `FakeKeycloak` (in-memory Admin REST recording every call).
- No other file touched.

## Contract / shape
- CLI: no mode ⇒ offline desired-state JSON (no KC, no creds; unchanged default). `--plan` (alias `--dry-run`, same dest) ⇒ GET only, one line per item `+ create …` / `~ update …  [detail]` / `= ok …`, then `summary: N create, M update, K ok, F failed`. `--apply` ⇒ writes, then `verify` = a fresh quiet GET-only pass that must find 0 create/update (else exit ≠ 0). `--plan` and `--apply` are mutually exclusive.
- Realm guard: default `ain-dev` (or env `KC_REALM`); any other realm needs `--allow-realm <same>`, checked before any HTTP call (exit ≠ 0).
- `--web-origin` / env `WEB_ORIGIN` REQUIRED for plan/apply, validated `scheme://host[:port]` (no host hardcoded). URL: `--url` / `KC_URL` as before, no default.
- HTTP: `KC.req` refuses anything but GET/POST/PUT (RuntimeError), and refuses non-GET when dry.
- Desired state:
  - `agentos-api` client roles = `sorted(services.api.auth.VALID_ROLES − IMPLICIT_ROLES)` (26 today; `APP_ROLES` removed). `tenant.member` never created. Import failure propagates (no fallback).
  - `agentos-bff` = the client from `agentos-realm.template.json` rendered with the origin (same SoT `provision-bff-client.py` uses on kind): confidential, standard flow + DAG on, redirect `<origin>/bff/auth/callback`, `post.logout.redirect.uris` `<origin>/login`, PKCE S256, `fullScopeAllowed: true`; default scopes basic/profile/email/roles.
  - `rai-cowork` = `provision-rai-cowork.py::desired_client()` + `fullScopeAllowed: true`; scopes = its `WANTED_DEFAULT_SCOPES` / `WANTED_OPTIONAL_SCOPES`.
  - Both v3 clients: mappers `chain-groups` (full path), `identity-provider` (user-session note), `agentos-api-audience`, `departments` — taken by name from the template's bff client.
  - Legacy clients (agentos-web/api/runtime-*/admin): create-if-absent only (an existing one is not re-shaped — kind's `agentos-api` is bearerOnly and must stay so). agentos-web + runtime mappers kept (same configs as before), now reconciled (create or config-merge).
  - Groups `/chains/{fptshop,long_chau}`; agentos-admin SA realm-management roles; agentos-admin secret from `KC_AGENTOS_ADMIN_SECRET` now compared with `GET …/client-secret` ⇒ `= ok` when equal (idempotent), value never printed.
- Reconcile rules (generic, no per-client branches): mapper matched by name, else by (type, claim.name | included.client.audience) ⇒ a v2 `groups` mapper counts as `chain-groups` (prints `(as groups)`); drift ⇒ config merge PUT. Lists (redirectUris…) and `post.logout.redirect.uris` (`##` list) are unioned, never shrunk. Client PUT body never carries `secret` or `protocolMappers`. Scopes attached through the sub-resource (reuses `_client_scopes.resolve_scopes` / `sync_client_scopes`).
- Group lookups paged explicitly (`/groups?search=chains&max=500`, `/children?max=500`), same query as `_chain_groups.py` (shared realm has many groups; Keycloak pages by default).

## Tests (real output)
`.venv/bin/python -m pytest services/tests/test_provision_ain_realm.py -n 0 -q` → **12 passed in 7.48s**. `ruff check` (3 files) → All checks passed. `lint-guardrails.sh` → no finding on these files.
- Baseline before change: 2 failed / 2 passed — `test_admin_sa_roles_match_contract` + `test_plan_surfaces_admin_client_and_roles` were already red (test contract listed 4 roles; code has 6). Fixed the TEST contract with evidence: `services/runtime/keycloak_client.py:306-330` reads `GET /clients?clientId=` + `/clients/{id}/roles` ⇒ needs `view-clients` + `query-clients`.
- New: plan diff on fixture realm (bff `~ update` incl. DAG + post-logout, mappers by shape, rai-cowork `+ create`, missing role/group/SA roles, admin secret `~`), plan writes nothing; apply ×2 ⇒ second run all `= ok` + `verify OK`, bff secret never sent in a PUT, no duplicate mappers; kind-shaped bff (template + realm default scopes) ⇒ all `= ok`; `--realm foo` refused (also with `--allow-realm bar`) before any HTTP call, accepted with `--allow-realm foo`; no DELETE ever + `KC.req` refuses DELETE / dry PUT; stdout of plan/apply/apply/offline contains none of bff secret, admin secret, admin password, token; role list == `VALID_ROLES − IMPLICIT_ROLES`, `APP_ROLES` gone; `--web-origin` required + validated.

## Context7 / versions
No new dependency (stdlib `urllib`, `argparse`). Keycloak Admin REST behaviour relied on (client PUT ignores mappers/scopes and keeps the secret when absent; children paging) follows the existing in-repo helpers (`_client_scopes.py` doc, `_chain_groups.py` `max=500`) — not re-verified via Context7 in this slice (`unverified` beyond the repo's prior verification).

## Autonomous decisions
1. `fullScopeAllowed: true` (not scope-mapping): kind runs with Keycloak's default true (template does not override) and that is what puts the user's client roles in `resource_access`; scope-mapping would need re-sync whenever `VALID_ROLES` grows.
2. `departments` mapper included on both v3 clients (task listed groups/idp/audience): it is on kind's bff/cowork, ADR-0054 KB hint, and in the IT checklist. `chain-tenant` attribute mapper NOT required (humans' tenant is group-only, TD-0628); extra mappers on a client are left alone.
3. `--plan` == `--dry-run` (connect, GET only); the old offline JSON stays the no-flag default (so offline inspection still works without creds).
4. Post-logout URI = `<origin>/login` (what the BFF sends: `values-local.yaml` `AGENTOS_BFF_OIDC_POST_LOGOUT_URI`, template). The s2-e IT checklist said `<origin>/`; additive union keeps both.
5. agentos-bff secret is NOT managed (IT/Vault own it on ain-dev; `provision-bff-client.py` owns it on kind). On a fresh create Keycloak generates one — IT must align it with `AGENTOS_BFF_OIDC_CLIENT_SECRET`.

## Stage 3 — exact commands against kind (do not run against ain-dev)
Credentials: kind admin user `admin`, password in Secret `keycloak` key `admin-password`, ns `agentos-infra` (same source as `provision-rai-cowork.py::admin_token`). Pass via stdin, never printed / never argv:
```bash
kubectl --context kind-agentos port-forward -n agentos-infra svc/keycloak 18080:80 &
creds() { printf 'admin\n'; kubectl --context kind-agentos get secret keycloak -n agentos-infra \
  -o jsonpath='{.data.admin-password}' | base64 -d; printf '\n'; }
ARGS="--realm agentos --allow-realm agentos --url http://127.0.0.1:18080 --web-origin https://agentos.test:8443"
unset KC_ADMIN_USER KC_ADMIN_PASS KC_AGENTOS_ADMIN_SECRET
creds | .venv/bin/python infra/keycloak/provision_ain_realm.py $ARGS --plan
creds | .venv/bin/python infra/keycloak/provision_ain_realm.py $ARGS --apply   # ends "verify OK"
creds | .venv/bin/python infra/keycloak/provision_ain_realm.py $ARGS --apply   # all "= ok"
```
Expected first apply on kind (static reasoning, NOT run): `+ create mapper identity-provider on rai-cowork`; `+ create` the 26 client roles on `agentos-api` (kind uses realm roles, so these are unassigned, harmless); `+ create` agentos-admin SA roles view-clients/query-clients if missing; possibly `~ update` runtime mapper configs (adds `introspection.token.claim` / `userinfo.token.claim`). agentos-bff should be all `= ok` (its local `access.token.lifespan=90` is not in the desired state ⇒ untouched). Then `make e2e-sso` must stay green.

## Open issues / ledger candidates (orchestrator assigns IDs)
- P3 docs: `infra/keycloak/README.md` + `docs/_handoff/v3-sso-login-s2-e.md` describe `--plan` as offline; now `--plan` = GET-only diff, offline = no flag. README is T-7's file.
- P3 infra: legacy `agentos-web` `DEFAULT_WEB_URLS` still hardcodes v2 hosts (`ci-agent.frt.vn`, `agentops.test`) — only used if agentos-web is absent; v3 does not use agentos-web. Candidate: drop agentos-web from the shared-realm desired state once v2 retires.
- P3 docs: IT checklist s2-e S-1 says "Direct access grants OFF" and post-logout `<origin>/`; superseded by S-1b (DAG on) and `/login` — T-7 runbook should state the provisioner output instead.

---
# Stage 1 — T-3 (R-3, D-5): migrate_client_roles_v2_to_v3.py

## Files changed (new)
- infra/keycloak/migrate_client_roles_v2_to_v3.py (241 LOC, budget 500)
- services/tests/test_migrate_client_roles.py (243 LOC, budget 800)

## Contract / shape
- Valid target roles = `services.api.auth.VALID_ROLES - services.api.auth.IMPLICIT_ROLES`
  (imported at run time via repo root on sys.path; no copied list, no fallback constant).
  Verified now: 26 roles, `tenant.member` excluded.
- Keycloak admin REST used (realm-scoped, shared realm):
  GET /clients?clientId=… · GET /clients/{v3}/roles (paged) · GET /users (paged, first/max=100)
  · GET /groups (paged) + GET /groups/{id}/children (paged, recursive) ·
  GET /{users|groups}/{id}/role-mappings/clients/{uuid} · POST same path (add-only).
  Token: POST /realms/<KC_ADMIN_REALM|master>/protocol/openid-connect/token (admin-cli).
- HTTP layer allowlist {GET, POST}; any other method raises RuntimeError (never DELETE/PUT).
- Output: table `TYPE NAME ROLE ACTION` (action: assign / already / UNKNOWN /
  skipped (per-user only, OQ-4) / skipped (missing on agentos-api)), WARNING lines for
  group-held platform.admin, then `<DRY-RUN|APPLY> totals: to_assign=N already=N unknown=N skipped=N`.
- Exit codes: 0 ok · 2 unknown > 0 (both dry-run and apply; unknown never assigned) ·
  3 a valid role is missing on agentos-api (run provision_ain_realm.py --apply first).
- Realm guard: only `ain-dev` unless `--allow-realm <realm>`. URL: `--url` or env KC_URL, no default.
- Credentials: env KC_ADMIN_USER/KC_ADMIN_PASS or stdin "user\npass"; no CLI flag; never printed.

## Tests (real output)
`.venv/bin/python -m pytest services/tests/test_migrate_client_roles.py -n 0 -q` → **11 passed in 7.03s**
(dry-run table+totals; apply×2 ⇒ to_assign 0; no DELETE + client refuses DELETE/PUT;
UNKNOWN not assigned + exit 2; group platform.admin not copied + WARNING; target-missing exit 3;
user pagination over 2 pages + subgroup traversal; no credential CLI flags + ONE-SHOT in help/docstring;
realm guard + no default URL; env creds, secret/token never in output or URLs;
valid_target_roles == VALID_ROLES - IMPLICIT_ROLES against the real auth module).
`ruff check` both files → All checks passed. `scripts/lint-guardrails.sh` (whole repo) → no hit on these files.

## Context7 / versions
No new dependency (stdlib urllib only, same as migrate_users_ho_to_ain.py). Keycloak 26.x admin
REST endpoints above are the same ones the existing provisioner/migrator use; `/groups/{id}/children`
(paged subgroups) exists since KC 23 — target KC 26.x. Context7 not queried (no library added).

## Autonomous decisions
- Self-contained admin-REST helper (did not import provision_ain_realm.py — in-flight edits by T-2).
- Transport injectable (`main(argv, transport=...)`) so tests fake the HTTP layer; real = urllib.
- Unknown roles ⇒ exit 2 in apply mode too (fail-loud), after assigning the valid ones.
- Valid role absent on agentos-api ⇒ counted `skipped`, exit 3 (precondition gap, not silent).
- Group-held platform.admin counted as `skipped` with a WARNING line (OQ-4), per-user copied.
- Only direct client-role mappings are read (not composite/effective) — copies what was assigned.

## IT command lines (ain-dev) — run by IT, never by agents
```bash
# 1) dry-run (default mode; exit 2 if UNKNOWN roles, 3 if v3 roles not provisioned)
KC_URL=https://<company-keycloak> KC_ADMIN_USER=<admin> KC_ADMIN_PASS=<pass> \
  python infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --dry-run
# (or pipe creds:  printf '%s\n%s\n' "$U" "$P" | KC_URL=... python ... --realm ain-dev --dry-run)

# 2) apply (after B reviews UNKNOWN + WARNING lines)
KC_URL=https://<company-keycloak> KC_ADMIN_USER=<admin> KC_ADMIN_PASS=<pass> \
  python infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --apply

# 3) verify idempotency: re-run --dry-run ⇒ totals to_assign=0
```
Prerequisite: provision_ain_realm.py --realm ain-dev --apply (T-2) so agentos-api roles exist.

## Tech-debt candidates
None.

---
# Stage 1 — T-4 (R-4 / D-4) BFF session hygiene — done

Harness component: Security/Governance (session lifecycle at the BFF ↔ Keycloak boundary).

## Files changed
- `services/bff/src/oidc.ts` — `start()` always sets `prompt=login` (via `buildAuthorizationUrl` params);
  new `OidcService.endSessionBackchannel(refreshToken): Promise<IdpLogoutOutcome>` (never throws),
  `IDP_LOGOUT_TIMEOUT_MS = 5000`, `IdpLogoutOutcome` type, private `clientAuthFor()`.
- `services/bff/src/logoutRoute.ts` (NEW) — `POST /auth/logout` moved out of authRoutes (size budget:
  authRoutes was exactly 500 LOC, now 467). oidc session ⇒ front-channel unchanged; password session
  (when OIDC configured) ⇒ back-channel; no-OIDC (core ROPC) ⇒ 204 as before.
- `services/bff/src/authRoutes.ts` — calls `registerLogoutRoute(app, deps)`; header comment; dropped unused imports.
- `services/bff/src/metrics.ts` — new counter `agentos_bff_idp_logout_total{result}`,
  result ∈ ended | unsupported | no_refresh_token | http_error | unavailable (`IdpLogoutResult` type).
- Tests: `test/sso.test.ts`, `test/passwordLogin.test.ts`, `test/authRoutes.test.ts` (fakes gain `endSessionBackchannel`).

## Contract / shape
- `/bff/auth/oidc/start` → 302 to authorize URL now always carries `prompt=login` (+ `kc_idp_hint` when idp given).
- `POST /bff/auth/logout`:
  - oidc session: 200 `{end_session_url}` (id_token_hint + post_logout_redirect_uri) — unchanged.
  - password session + OIDC configured: 204, after server-side POST `end_session_endpoint`
    (`application/x-www-form-urlencoded`: `refresh_token`, `client_id`, `client_secret` = client_secret_post,
    or `client_id` only when no secret — same method `client.discovery` picks by default).
    Sent through `configured[client.customFetch]` (so `AGENTOS_BFF_OIDC_INTERNAL_ISSUER` routing applies),
    `redirect: 'manual'`, `AbortSignal.timeout(5000)`.
  - Keycloak non-2xx / network / timeout / discovery failure ⇒ still 204, local session already destroyed,
    `log.warn({status, oauthError, err})` (no tokens, no body), metric incremented.
- Order: local session destroyed + cookies cleared BEFORE any Keycloak call.

## Tests (real output)
`cd services/bff && npm run check` → tsc OK, eslint --max-warnings=0 OK, vitest **13 files, 238 passed**.
`npm run build` → exit 0.
Red-when-reverted verified: removing `prompt=login` ⇒ 2 sso tests fail; removing back-channel call ⇒ 4 passwordLogin tests fail.
New tests: prompt=login with/without idp (real openid-client); endSessionBackchannel form/method/signal
(real openid-client); unsupported when no end_session_endpoint; password logout end-to-end through the route
(refresh_token + client_id agentos-bff + client_secret, metric `ended`); Keycloak 400 / 500 / network ⇒ 204 +
metric `http_error`/`unavailable`; SSO logout still front-channel and does NOT call back-channel.
secret-scan.sh on changed files: CLEAN (BLOCK=0 WARN=0).

## Context7 / versions
- openid-client: installed **6.8.8**, `npm view openid-client version` = **6.8.8** (latest). Context7 `/panva/openid-client`:
  `buildAuthorizationUrl(config, params)` (any extra params incl. `prompt`), `buildEndSessionUrl(config, {id_token_hint, post_logout_redirect_uri})`
  front-channel only — **no helper for back-channel/refresh-token logout** ⇒ POST done by hand but reusing the
  library's `ClientAuth` (`client.ClientSecretPost` / `client.None`) and `client.customFetch` channel.
- Keycloak (Context7 `/keycloak/keycloak`): `LogoutEndpoint.logout()` POST with `refresh_token` ⇒ `logoutToken()`:
  authorizes client, verifies refresh token, back-channel logs out the user session, 204. `OIDCLoginProtocol.requireReauthentication`
  ⇒ only `prompt=login` (not `select_account`) bypasses the SSO cookie.
  NOTE: Keycloak docs flag the direct refresh_token logout call as a "non-standard legacy format" (still supported in 26.x).

## Autonomous decisions
1. Logout route extracted to `logoutRoute.ts` (authRoutes at 500-LOC budget).
2. Dedicated counter `idp_logout_total{result}` rather than overloading `session_total` — distinguishes ended vs failure modes.
3. Timeout 5 s as module-owned constant (`IDP_LOGOUT_TIMEOUT_MS`), not config (no new flag; spec says "bounded").
4. Back-channel call is awaited (bounded) so Keycloak session is gone before the 204 returns (R-4 acceptance: admin API count 0).

## Open issues / debt candidates (orchestrator assigns IDs)
- TD-candidate P3: Keycloak labels the refresh_token logout call legacy/non-standard; if removed in a future Keycloak,
  alternative = admin API `DELETE /users/{id}/sessions` via service account or token revocation. Kind lane R-6 must prove it on 26.x.
- Timeout path (AbortSignal fires) is covered only by asserting a signal is passed, not by a real hanging fetch.

