# v3-identity-access-layer — stage 2 done (2026-10-22)

Orchestrator gate: ui-v2 `check:fe` clean + vitest 1036 passed (109 files); BFF 240 passed; test_sso_smoke_script 13 passed.

---
# Stage 2 — T-5 (R-5 / D-6) "chưa có quyền" frame — notes

## Files changed
- NEW `services/ui-v2/src/components/NoPermission.tsx` (47 LOC): shared frame, semantic tokens only, `role="alert"`, `aria-labelledby`, CTA via `useNavigate()` → `/overview` (label from `navLabel`).
- NEW `services/ui-v2/src/components/NoPermission.test.tsx` (10 tests): component + AppShell route gate.
- `services/ui-v2/src/components/AppShell.tsx` (86 → 119 LOC): route gate. Gate source = `NAV_ITEMS` ∪ `ADMIN_SECTIONS` (components/admin/AdminPage.tsx) entries that carry `capability`, longest-prefix match (same rule as `activeNavPath`). No new routes, no new nav items.
- `services/ui-v2/src/lib/http.ts`: `NO_PERMISSION_MESSAGE` (single source of the sentence), `ApiError.permissionDenied`, `isPermissionDenied(err)`. A permission-gate 403 gets `message = NO_PERMISSION_MESSAGE`.
- `services/ui-v2/src/lib/apiAuth.test.ts`: +6 tests (403 mapping incl. 3 negative cases, non-JSON body, /auth/me boundary FE side).
- `services/bff/test/contracts.test.ts`: +2 tests (/auth/me boundary BFF side).
- `docs/guide/user-guide.html` (`#login-no-permission`) + `docs/guide/agentops-user-guide.html` (`#s2-no-permission`): short section.

## Behaviour / contract
- Gate decision: `gate = requiredCapability(pathname)`; if `gate` and `/auth/me` loading → `<Spinner/>` (page not mounted, no API calls fired); if `resolved && !can(gate)` → `<NoPermission capability={gate}/>`; otherwise children. Same fail-open as nav: empty or unknown `capabilities` → render the page, backend still decides.
- Covered direct URLs, e.g. `/kb-admin` (kb.admin), `/admin/rbac` (rbac.admin), `/admin/tenants` (tenants.admin), `/workforce/:id` (workers.read), `/content-safety` (guard.admin), `/audit` (audit.read), `/insights` (metrics.read), `/tasks` (tasks.manage), `/skill-type-proposals` (skill_type.list). Ungated: `/kb-chat`, `/overview`, `/workflows*`, `/approvals`, `/runs`, `/settings`, etc.
- No-tenant users: unchanged. They never reach AppShell: core `/auth/me` → BFF `isNoTenant` → Login `NO_TENANT_MESSAGE` "Tài khoản chưa được gán đơn vị — liên hệ quản trị hệ thống" (`pages/Login.tsx`, untouched).
- 403 envelope (verified): `require_permission` raises `HTTPException(403, "requires one of roles for '<perm>': [<allowed_roles>]")`; `legacy_http_exception_handler` → `{"detail": "<string>"}`. There is NO structured `allowed_roles` field. Match = 403 + `detail` string matching `/^requires one of roles\b/` (also covers `routes_streams.py`). Not matched: BFF CSRF 403, canonical 403 with `code`, other legacy 403 strings.

## Playwright-assertable hooks
- `data-testid="no-permission"` (section, `role="alert"`)
- `data-testid="no-permission-message"`, exact text: `Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị`
- `data-testid="no-permission-capability"`, text: `Quyền cần có: <perm>` (e.g. `kb.admin`)
- heading `Chưa có quyền` (h1); button `Về Giới thiệu chung` → `/overview`

## Boundary /auth/me ↔ BFF ↔ FE (read all three sides)
- core `routes_auth.py::auth_me` returns `capabilities` (contract `AuthMe`, required).
- FE reads capabilities ONLY through `api.me()` → `/bff/api/auth/me` → BFF proxy (byte passthrough) → `User.capabilities` (`lib/types.ts`). FE has no `SessionUser` type; the FE type is `User`.
- BFF `sessionUserFrom` (session.ts) does NOT carry `capabilities` (it keeps username/email/name/roles/groups). The spec row "/auth/me ↔ sessionUserFrom ↔ SessionUser carry identical capabilities" does not match the code. Decision (autonomous, safest): keep it that way. Capabilities are computed at request time from the RBAC matrix. A copy in the session would go stale after an admin remap until the user signs in again. Tests pin this: proxy passthrough equality, plus `sessionUserFrom(AuthMe)` toEqual the 5 profile fields. **Orchestrator: amend the spec boundary row wording.** Note: if a parallel agent adds a field (e.g. tenant_id) to `sessionUserFrom`, that toEqual must be updated.

## Test results (real output)
- `cd services/ui-v2 && npm run check:fe` → lint OK, fe-tokens `violations=0 … OK`, tsc OK, tsc e2e OK.
- `cd services/ui-v2 && npm run test` → `Test Files 109 passed (109)`, `Tests 1036 passed (1036)`.
- `cd services/bff && npm run check` → `Test Files 13 passed (13)`, `Tests 240 passed (240)` (tsc + eslint clean).
- Context7: not needed (no new dependency; react-router `useNavigate`, TanStack Query already in use).

## Open items / integration requests (files outside my list)
1. **E2E break (expected by design):** `services/ui-v2/e2e/kb.spec.ts` test "7 · chỉ kb.read … vào /kb-admin bị chặn" (lines ~280-287) asserts the old banner "Bạn chưa được cấp quyền quản trị kho văn bản (kb.admin)" plus "Không tải được danh sách văn bản". With the gate the page is not mounted. Replace with: `await expect(page.getByTestId("no-permission")).toBeVisible(); await expect(page.getByTestId("no-permission-message")).toHaveText("Tài khoản chưa có quyền dùng chức năng này — liên hệ quản trị"); await expect(page.getByTestId("no-permission-capability")).toContainText("kb.admin");`.
2. **Shared formatter:** `lib/teachErrors.ts::formatApiError` still returns its own 403 copy ("Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng."). Proposed one-liner: `if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;` before the 403 branch. The per-module mappers (`guardApi`, `recordingApi`, `approvalsApi`, `DocumentUploadForm`) also keep their own 403 strings. Proposed TD-1000-range row: "P3 ui — per-module 403 copy diverges from NO_PERMISSION_MESSAGE; route all through isPermissionDenied". The guide therefore does NOT claim that every rejected action shows the sentence.
3. Page-level ErrorNote banners ("Bạn chưa được cấp quyền … ") in KbAdmin, GuardAdmin, Audit, Tasks, Workforce, SkillTypeProposals and AdminPage are now unreachable through the gated routes when caps are resolved. They are left as is (out of my files). Candidate P3 cleanup row.
4. Small DRY note (P3): `AppShell.requiredCapability` repeats the longest-prefix loop of `lib/nav.ts::activeNavPath`. The reason is that `activeNavPath` is typed `readonly NavItem[]` (requires `icon`). Widening it to `readonly Pick<NavItem,"to">[]` in nav.ts would let AppShell reuse it.
5. Backend envelope (P3 suggestion): the 403 carries `allowed_roles` only inside a message string. A structured field (e.g. canonical `code: PERMISSION_DENIED` + `permission`) would let the FE stop matching on text.

---
# Stage 2 — T-6b (R-6b) `scripts/sso-smoke.sh`

## Files
- `scripts/sso-smoke.sh` (new, 190 LOC, bash 3.2, executable)
- `services/tests/test_sso_smoke_script.py` (new, ~190 LOC)

## Contract
`scripts/sso-smoke.sh <base-url> [--idp <alias>]... [--insecure] | --help`
- Start: `<base>/bff/auth/oidc/start?idp=<alias>` (route + param verified in `services/bff/src/authRoutes.ts:365`; BFF maps `idp` → `kc_idp_hint`, `oidc.ts:311`).
- Default aliases `frt-identity frt-identity-lc` (spec v3-sso-login R-2; same aliases on local kind via `provision-idp-sim.py` IDP_ALIASES).
- Hop names: hop 1 = `bff-start`; path `*/broker/*/login` = `broker`; before broker = `keycloak-auth`; after broker = `idp-login`.
- Per hop: `curl -q` (no ~/.curlrc), no `-L`, `--max-redirs 0`, transient cookie jar in `mktemp -d` (removed on EXIT), Location via `%{redirect_url}` (relative resolved). MAX_HOPS=12.
- Output row: IDP · HOP · host+path (scheme/query/fragment/userinfo stripped) · status · Location host. No headers/Set-Cookie printed.
- Fails (exit 1, `FAIL [<idp>] <hop>: …` on stderr): curl error, 4xx/5xx, 3xx without Location, Keycloak error page (`We are sorry` / `kc-error-message`), 2xx before reaching `idp-login`, >MAX_HOPS. Usage errors exit 2.
- TLS verified by default; `--insecure` refused unless base host is `*.test`/`*.localhost`/localhost/127.0.0.1, and `-k` is applied only to hops on such hosts. Plain http only for localhost/127.0.0.1 (base and every hop).

## Tests
`.venv/bin/python -m pytest services/tests/test_sso_smoke_script.py -n 0 -q` → **13 passed** (happy chain + table; no query/cookie values in output; first hop sends no cookie; broker 500 names `broker`; Keycloak error page; chain ends at Keycloak form; 302 without Location; one broken idp fails run; 4 usage guards; --help). ruff clean; `secret-scan.sh` on both files: CLEAN.

## Local kind run (read-only, no credential)
`agentos.test` does not resolve on this host (CLAUDE.md uses `--resolve`), so a first plain run failed loud at bff-start (curl exit 6). Rerun with a throw-away scratchpad curl shim adding only `--resolve agentos.test:8443:127.0.0.1` (deleted after):
```
frt-identity     bff-start      agentos.test:8443/bff/auth/oidc/start                       302  agentos.localhost:8443
frt-identity     keycloak-auth  agentos.localhost:8443/auth/realms/agentos/protocol/openid-connect/auth 303
frt-identity     broker         agentos.localhost:8443/auth/realms/agentos/broker/frt-identity/login    303
frt-identity     idp-login      agentos.localhost:8443/auth/realms/idp-sim/protocol/openid-connect/auth 200
(same 4 hops for frt-identity-lc)  → exit 0, all chains OK
```
Not run against ci-agentos.frt.vn (orchestrator does).

## Autonomous decisions
- Hops classified by URL path (not position) so extra internal IdP redirects are tolerated as `idp-login`.
- No `--resolve`/`--max-hops` flags added (minimal scope).
- Context7: n/a (curl/bash only, no library). curl `%{redirect_url}` / `-q` are long-standing stable options.

## Tech debt candidates
None.


---
## T-5b (structured 403, root fix of D-6)
# Stage 2 — T-5b (R-5 / D-6 root fix) structured RBAC 403 — notes

## Location
Harness component: Governance (RBAC gate) → its error boundary (canonical error contract).
Canonical path reused: `AppException` + `error_registry` code `PERMISSION_DENIED` (already registered,
category permission, 403) + `extensions` (RFC 9457 §3.1, serialized by `error_handlers.build_problem_dict`).
Template: `errors.py::workflow_problem` (factory returning AppException).

## Files changed
- `services/api/errors.py` (+28): NEW factory `permission_denied(permission) -> AppException`.
- `services/api/auth.py`: ONLY the `require_permission` raise site (+ import). Was
  `HTTPException(403, "requires one of roles for '<perm>': [roles]")`.
- `services/api/routes_streams.py`: the 3 SSE inline gates (`sse.run` ×2, `sse.approvals`) — same
  `authorize` evaluator, same family of string 403 → same factory; dropped unused `HTTPException` import.
- `contracts/openapi/agentos-core.yaml`: NEW schema `PermissionDeniedProblem` (allOf `KbProblem` +
  `code: const PERMISSION_DENIED` + required `permission`); `responses.Forbidden` now
  `application/problem+json` anyOf [PermissionDeniedProblem, KbProblem] + legacy `application/json` Error;
  `responses.KbForbidden` + problem+json; `KbErrorEnvelope` description no longer says "RBAC 403".
- `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` regenerated (gen.sh, toolchain symlinked
  from the main checkout for the run, symlinks removed after; rust unchanged).
- `services/tests/test_rbac_deny_envelope.py` (NEW, 5 tests).
- FE: `lib/http.ts` (`isPermissionGateProblem`: 403 + `code === "PERMISSION_DENIED"` + non-empty string
  `permission`; text regex removed), `lib/teachErrors.ts::formatApiError`, `lib/guardApi.ts::guardErrorMessage`,
  `lib/recordingApi.ts::recordingErrorMessage`, `lib/approvalsApi.ts::{approvalErrorMessage,taskErrorMessage}`,
  `components/kb/DocumentUploadForm.tsx::uploadErrorMessage` — each `if (isPermissionDenied(error)) return
  NO_PERMISSION_MESSAGE;` before its own 403 copy. Tests: `lib/apiAuth.test.ts` (rewritten 403 block),
  NEW `lib/permissionDeniedMappers.test.ts` (10), `DocumentUploadForm.test.tsx` (+1).
- Guides: `docs/guide/user-guide.html#login-no-permission`, `agentops-user-guide.html#s2-no-permission` —
  one sentence: the listed actions now show the same message; other screens keep their own text.

## Contract / shape (403 from the RBAC gate)
`application/problem+json`, header `X-Trace-Id`:
`{type:"/problems/permission-denied", title, status:403, detail:"Tài khoản chưa có quyền '<perm>' để dùng chức
năng này." (en: "requires permission '<perm>'"), instance, code:"PERMISSION_DENIED", category:"permission",
location:{scope:"request"}, context, resolution:{detail}, retryable:false, trace_id, errors:null,
permission:"<perm>"}`. Metric label moves from `LEGACY_HTTP_ERROR/legacy` to `PERMISSION_DENIED/canonical`.

## Autonomous decisions
1. **No role list in the payload** (neither field nor inside `detail`): the old contract never exposed a
   structured role list; it is matrix-internal and changes on admin remap. `permission` only. Pinned by test.
2. `permission` presence = the discriminator between the RBAC gate and domain `PERMISSION_DENIED` problems
   (`_chat_dispatch`, `_run_start_service`, `_skills_access`… carry `reason`, no `permission`) — those keep
   their backend text in the FE.
3. Back-compat: `detail` stays a non-empty string → every consumer that reads `detail` still works. Checked:
   BFF proxy is byte passthrough (`proxy.ts`), BFF `isNoTenant` only reads `NO_TENANT`; no pytest asserted
   the old "requires one of roles" text (grep); FE only matched it in `http.ts` (now structural).
4. `require_role` (also "requires one of roles: …") left untouched: zero call sites in services/api.
5. In `formatApiError` and the mappers, non-gate 403s keep their previous copy (task: CSRF/other 403s keep
   their own text).
6. `lib/http.ts` stage-2 comment containing the literal `` `error.message` `` tripped the error-contract
   UI-risk inventory (false positive, `--check-baseline` rc=1 before this task); reworded the comment.

## Test results (real output)
- pytest (PG 5434, -n 0): `test_rbac_deny_envelope.py test_rbac*.py test_auth*.py test_error_contract*.py
  test_error_registry_definitions.py test_endpoint_auth.py test_cross_domain_rbac.py` → **377 passed**.
- Adjacent: `test_sse_streams test_gating_sse_approvals_tenant test_permission_shims test_tb_perm_approvals
  test_approvals_separation_of_duties test_kb_faq_lifecycle_doors test_kb_openapi_route_coverage
  test_kb_response_projection test_sso_providers test_routes_mcp_servers test_workforce_workers_api` →
  144 passed, 1 failed: `test_sse_streams.py::test_run_events_envelope_shape` — **pre-existing**: passes alone,
  fails when run together with `test_gating_sse_approvals_tenant.py`, and fails identically on a clean
  detached HEAD worktree (proved, worktree removed). Not caused by this change (allowed path, not deny).
- `scripts/error_contract_inventory.py --check-baseline docs/reports/error-contract-inventory.json` →
  "baseline guard passed", rc=0.
- `bash scripts/contracts/gen.sh` → 3 languages ok; `check.sh` reports drift only vs. git HEAD (uncommitted
  YAML+generated, regen deterministic) — passes once both are committed together.
- ui-v2 `npm run check:fe` rc=0; `npm run test` → **110 files / 1051 tests passed**.
- bff `npm run check` → **13 files / 240 tests passed**.
- ruff clean; secret-scan on all touched files: BLOCK=0 WARN=0 → CLEAN.
- Context7: n/a (no new dependency; RFC 9457 extension members already the repo's canonical pattern).

## Open items / TD candidates (TD-1000 range, orchestrator assigns)
- P3 ui — other per-module 403 mappers still ignore `isPermissionDenied`: `lib/adminApi.ts:322`,
  `lib/workforceApi.ts:344`, `lib/kbSourceApi.ts:52`, `lib/devicesApi.ts:185`, `lib/auditApi.ts:139`,
  `lib/insightsApi.ts:282`, `pages/KbChat.tsx:40`, `lib/templatesApi.ts:132` (check intent), `lib/kbFaqApi`
  (KB code objects). Route through NO_PERMISSION_MESSAGE.
- P3 docs — `docs/conventions/api-contract.md` §4 still says "BE uses `{detail}` only, no RFC 7807, 403 =
  require_role"; stale vs. the canonical problem contract (out of my files).
- P3 api — dead `auth.require_role` still raises the legacy string; delete or route through the factory.
- `docs/reports/error-contract-inventory.{json,html}` not regenerated (guard does not require it); legacy
  HTTPException count dropped by 4.
- Pre-existing order-dependent red: `test_sse_streams.py::test_run_events_envelope_shape` with
  `test_gating_sse_approvals_tenant.py` (ledger it).
