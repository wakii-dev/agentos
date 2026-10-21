# ADR-0006 — RBAC matrix: roles, principal source, endpoint mapping

**Status:** Accepted
**Auto-lock rationale (historical):** Single decision-maker (vendor.01@frt.vn) + audit-based: roles were already defined in `services/api/auth.py:23-52` (4 seed users, 5 distinct roles) and enforced via `require_role(*allowed)` factory at `services/api/auth.py:237-242`. Every `Depends(require_role(...))` call site in `services/api/app.py` was grep'd and is listed below verbatim. The original "gap" tag was required because the FE referenced roles (`admin.platform`, `workflow.publish`, `builder.<dept>`) that **did NOT exist** in the BE token claims — see Identified Gaps section. This ADR locked the BE-side role inventory as authoritative; FE drift was flagged for the Conformance Closure plan's Wave 3 cleanup. The two FE↔BE reconciliation gaps were closed on 2026-05-20 (see "Gap closure 2026-05-20" subsection below); Status flipped from `Auto-locked-with-gap` to `Accepted` at P4 (Stream D) of the same plan.
**PM revisit deadline:** 2026-08-19 (90-day regular cycle, restored after gap closure)
**Date:** 2026-05-20
**Decider:** vendor.01@frt.vn
**Affected pillars / streams:** Pillar 04 (BE — `auth.py`) · Pillar 03 (FE — S14 Workflow Builder, S15 Admin panels) · Pillar 06 (Governance — Keycloak group → role mapping)
**Related plan(s):** `docs/plans/roadmap-reset-master-plan.html` §4 row D-006

---

## Context

S14 Workflow Builder and S15 Admin panels both need RBAC gates on the FE. Audit reveals the role names referenced in FE code do NOT cleanly correspond to the role strings the BE issues in JWT claims, and a separate runtime policy engine (`services/runtime/policy.py`) has its own role list. This ADR enumerates **what the code actually does today** (authoritative roles + per-endpoint matrix) and flags the FE↔BE name mismatches.

**Audit evidence — Principal source:**

- `services/api/auth.py:23-52` — `SEED_USERS` dict (dev mode `AGENTOPS_DEV_AUTH=1`): 4 usernames.
- `services/api/auth.py:90-127` — Prod path delegates to Keycloak ROPC token endpoint (`/protocol/openid-connect/token`); decoded JWT pulls `realm_access.roles` (`auth.py:122-126`).
- `services/api/auth.py:173-196` (`current_principal`) — Roles resolution: prefer top-level `claims["roles"]` (dev), fallback to `claims["realm_access"]["roles"]` (Keycloak), then `[]`. Groups in parallel.
  - *Superseded (2026-10-20, TD-0255):* role resolution is now `services/api/auth.py::_extract_roles` — the de-duplicated **union** of `roles` + `realm_access.roles` + `resource_access[<API audience>].roles` (Keycloak client roles count too). Authoritative description: `docs/conventions/api-contract.md` §Bearer token. The audit lines above/below describe the 2026-05-20 code and are kept for history.
- `services/api/auth.py:237-242` — `require_role(*allowed)` → FastAPI dep that 403s if `Principal.has_any(allowed)` returns False.

**Roles in current ship (BE-authoritative, from `auth.py:23-51` `SEED_USERS[*]["roles"]`):**

| Role string | Seed user(s) | Description |
|-------------|--------------|-------------|
| `finance.tax_lead` | `finance.lead` | Senior finance: starts runs, manages sessions, publishes templates |
| `finance.operator` | `finance.lead` | Performs finance work: previews, runs |
| `finance.approver` | `finance.approver` | Decides approvals only |
| `finance.auditor` | `finance.auditor` | Read-only audit access (no `require_role` gate today; relies on `current_principal`) |
| `platform.admin` | `admin.platform` | Cross-cutting admin — superset of finance.* on every gated endpoint |

(Note: seed username `admin.platform` ≠ role string `platform.admin`. The dot is reversed. This is intentional in the BE seed but causes FE confusion — see Gaps below.)

**Audit evidence — Endpoint → role matrix (from `services/api/app.py`):**

| Endpoint | Method | Source line | Auth | Required roles |
|----------|--------|------|------|----------------|
| `/health`, `/healthz` | GET | 165, 170 | none | (public) |
| `/auth/login` | POST | 181 | none | (public; verifies credentials) |
| `/auth/me` | GET | 186 | `current_principal` | any authenticated |
| `/workflows`, `/workflows/{wf_id}` | GET | 193, 212 | `current_principal` | any authenticated |
| `/uploads` | POST | 222 | `current_principal` | any authenticated |
| `/uploads/preview` | POST | 246 (`require_role`) | gated | `finance.tax_lead`, `finance.operator`, `platform.admin` |
| `/runs` | POST | 304 (`require_role`) | gated | `finance.tax_lead`, `finance.operator`, `platform.admin` |
| `/runs`, `/runs/{run_id}` | GET | 348, 353 | `current_principal` | any authenticated |
| `/runs/{run_id}/cancel` | POST | 387 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/approvals` | GET | 415 | `current_principal` | any authenticated |
| `/approvals/{approval_id}/decide` | POST | 430 (`require_role`) | gated | `finance.approver`, `platform.admin` |
| `/runs/{run_id}/artifacts` | GET | 468 | `current_principal` | any authenticated |
| `/runs/{run_id}/source-files` | GET | 474 | `current_principal` | any authenticated |
| `/runs/{run_id}/source-files/{filename}` | GET | 496 | `current_principal_or_token` | any authenticated (also accepts `?t=` query token; download path) |
| `/artifacts/{artifact_id}/download` | GET | 529 | `current_principal_or_token` | any authenticated (also accepts `?t=`) |
| `/sessions/start` | POST | 607 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/sessions/{session_id}/capture` | POST | 639 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/sessions` | GET | 668 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/sessions/{session_id}` | GET | 690 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/sessions/{session_id}/revoke` | POST | 708 (`require_role`) | gated | `finance.tax_lead`, `platform.admin` |
| `/sessions/{session_id}/browser` (WS) | WS | 749-754 | manual check | `finance.tax_lead`, `platform.admin` (raw `principal.has_any(...)` at `app.py:752`) |
| `/api/runs/{run_id}/contributions` | GET | 814 | (no Depends) | **gap: no auth** |
| `/api/runs/{run_id}/agent-work` | GET | 832 | (no Depends) | **gap: no auth** |
| `/api/inbox` | GET | 925 | (no Depends) | **gap: no auth** |
| `/api/runs/{run_id}/audit` | GET | 971 | (no Depends) | **gap: no auth** |
| `/audit` | GET | 1081 | `current_principal` | any authenticated |
| `/api/templates/{tid}/drafts` | POST/GET/PUT/DELETE | 1120, 1149, 1176, 1196, 1238 | `current_principal` | any authenticated |
| `/api/templates/{tid}/drafts/{did}/publish` | POST | 1256 (`require_role`) | gated | `platform.admin`, `finance.tax_lead` |
| `/api/templates/{tid}/validate` | POST | 1292 | `current_principal` | any authenticated |
| `/api/templates/{tid}/dry-run` | POST | 1341 | `current_principal` | any authenticated |
| `/api/internal/agent-invocations/{id}/progress`, `…/finish` | POST | 1386, 1402 | internal | (internal; check token header — verify) |
| `/api/agents`, `/api/agents/{agent_id}`, `/api/capabilities` | GET | 1426, 1446, 1472 | (verify) | (catalog reads) |
| `/api/notifications/*` (router) | * | `routes_notification.py:19` | `current_principal` (router-level) | any authenticated |

**Audit evidence — Runtime policy (`services/runtime/policy.py:23-26`):** orthogonal role table for Session Vault actions:

| Action | Allowed roles |
|--------|---------------|
| `read` | `platform.admin`, `finance.tax_lead`, `finance.operator`, `finance.approver` |
| `fetch_invoice` | `platform.admin`, `finance.tax_lead`, `finance.operator` |
| `resubmit` | `platform.admin`, `finance.approver` |

**Audit evidence — FE role usage:**

- `services/ui/src/hooks/useBuilderRBAC.ts:20-26` — Checks `roles.includes("admin.platform")` (**wrong**: BE issues `platform.admin`). Also references `workflow.publish` and `builder.<department>` roles (**gap**: do NOT exist in `SEED_USERS`).
- `services/ui/src/components/composite/CommandPalette.tsx:44-47` — Admin command items gated by `roles: ["admin.platform"]` (**wrong**: see above).
- `services/ui/src/App.tsx:63-66` — Routes `/admin/users`, `/admin/runners`, `/admin/policies`, `/admin/departments` are NOT role-gated at the route level; only `Protected` (any authenticated) wraps them. Admin pages need explicit gates.

## Decision

The platform RBAC contract MUST be:

1. **Authoritative role list (closed set, BE-issued via Keycloak in prod, dev seed in `auth.py:23-52`):**
   - `platform.admin` — cross-cutting admin
   - `finance.tax_lead` — senior finance ops
   - `finance.operator` — finance work
   - `finance.approver` — approvals
   - `finance.auditor` — read-only audit
2. **No FE-only roles.** Any role the FE checks MUST be present in the BE token claims. The names `admin.platform`, `workflow.publish`, `builder.<dept>` referenced in `useBuilderRBAC.ts` and `CommandPalette.tsx` are **legacy / aspirational** — they MUST be renamed to existing roles OR added to the seed + Keycloak realm.
3. **`role-vs-username` rule:** dot order is `<category>.<level>` (e.g., `platform.admin`, `finance.approver`). Reverse-ordered strings like `admin.platform` are usernames or legacy and MUST NOT appear in `require_role(...)` or FE `roles.includes(...)` checks.
4. **Endpoint defaults:** every `services/api/app.py` route that mutates state MUST have an explicit `require_role(...)` gate. Pure-read routes MAY use `current_principal` only. Routes currently missing auth (see "**gap: no auth**" rows in table) MUST be retrofitted.
5. **WebSocket auth:** manual `principal.has_any(...)` is acceptable but MUST mirror the `require_role` allowlist of the closest related HTTP endpoint.
6. **Download endpoints** MAY use `current_principal_or_token` (accepts `?t=<JWT>`) — explicit list: `/runs/{run_id}/source-files/{filename}`, `/artifacts/{artifact_id}/download`. No new endpoint adds the `?t=` shortcut without an ADR.
7. **Runtime policy table** (`services/runtime/policy.py:23-26`) is the authoritative source for Session Vault action gating; HTTP endpoint gates MUST be a superset (no HTTP endpoint allows a role that the runtime policy denies for the same action).

## Identified Gaps (must fix in W2.x)

These are tracked as P1 in the SDD verification table; W2.1 BE convention will create tickets:

- **[P1]** ~~FE references `admin.platform` as a ROLE in 4 locations (`useBuilderRBAC.ts:20`, `CommandPalette.tsx:44-47`, `__tests__/CommandPalette.test.tsx:11`, `Login.tsx:82` dev-hint). Token claims actually carry `platform.admin`. **Action:** rename FE checks to `platform.admin` (preferred — match BE) and update test fixtures + login dev-hint copy.~~ **CLOSED 2026-05-20 (Wave 3 Stream C):** 3 role call sites renamed to `platform.admin` (`useBuilderRBAC.ts`, 4× `CommandPalette.tsx`, `__tests__/CommandPalette.test.tsx`); `Login.tsx:82` dev-hint rotated the legacy seed username out in favour of `workflow.publisher` (a new W3 seed user), making `grep -rn "admin.platform" services/ui/src/` return 0 hits. The legacy `admin.platform` seed user still works for login — renaming the BE seed-user key itself is the separate P2 item below (intentionally deferred). See "Gap closure 2026-05-20" subsection below.
- **[P1]** ~~FE references `workflow.publish` and `builder.<dept>` roles (`useBuilderRBAC.ts:21-23`) that are NOT in `SEED_USERS`. **Action:** either (a) extend seed users with these roles and document, OR (b) collapse to `platform.admin` + `finance.tax_lead` per the publish endpoint's actual gate (`app.py:1260`).~~ **CLOSED 2026-05-20 (Wave 3 Stream C, Option C2):** chose option (a) — added `workflow.publish`, `builder.finance`, `builder.tax` to BE `auth.py::VALID_ROLES` + `SEED_USERS` and to the Keycloak realm export. See "Gap closure 2026-05-20" subsection below.
- **[P1]** Endpoints `/api/runs/{run_id}/contributions`, `/api/runs/{run_id}/agent-work`, `/api/inbox`, `/api/runs/{run_id}/audit` have NO `Depends(current_principal)` — public unauthenticated. **Action:** add `Depends(current_principal)` to all 4.
- **[P2]** Admin SPA routes (`/admin/users`, `/admin/runners`, `/admin/policies`, `/admin/departments` in `App.tsx:63-66`) are not gated by role at the route level; only `Protected` ensures login. **Action:** wrap with a `<RoleGuard roles={["platform.admin"]}>` (component to be created in W3.x).
- **[P2]** Username `admin.platform` (`auth.py:45`) is reverse-ordered from the role string convention. Rename the seed username to e.g. `platform.admin` (matches role) OR document the asymmetry. (Defer to W2.x; non-breaking either way.)

## Newly identified gaps (W4.1)

During W2.2 the `check-be-auth.mjs` enforcer flagged **5 additional** routes whose signatures lack `Depends(current_principal | require_role)`. These are NOT in the original gap list above; they were missed during the initial W1.2 audit because of stacked-decorator scanning limits. W4.1 captures them here (so the CI gate can reference a single ADR for the entire backlog) and adds them to `scripts/.be-checks-allowlist.json` with `expires=2026-07-19` (60-day retrofit slot, aligned with this ADR's revised PM revisit deadline).

| Endpoint | Method | Source line | Class | Required action |
|----------|--------|-------------|-------|------------------|
| `/api/internal/agent-invocations/{invocation_id}/progress` | POST | `services/api/app.py:1386` | Internal callback (runtime → API) | Add `Depends(verify_internal_token)` (helper to be authored when retrofit lands). Distinct from user JWT; do NOT use `current_principal`. |
| `/api/internal/agent-invocations/{invocation_id}/finish` | POST | `services/api/app.py:1402` | Internal callback (runtime → API) | Same as above. |
| `/api/agents` | GET | `services/api/app.py:1426` | Catalog read | Add `Depends(current_principal)` (any authenticated). |
| `/api/agents/{agent_id}` | GET | `services/api/app.py:1446` | Catalog read | Add `Depends(current_principal)` (any authenticated). |
| `/api/capabilities` | GET | `services/api/app.py:1472` | Catalog read | Add `Depends(current_principal)` (any authenticated). |

**Retrofit plan (deferred to a feature ticket, NOT W4.1):**
1. Implement `verify_internal_token` middleware in `services/api/auth.py` keyed off an env-bound shared secret (or mTLS once the runtime call path is in-cluster). Add the dep to both `/api/internal/agent-invocations/*` routes.
2. Add `Depends(current_principal)` to the three catalog reads (`/api/agents`, `/api/agents/{id}`, `/api/capabilities`). These are low-risk (read-only); the gate keeps them publicly unauth in the meantime via the allowlist.
3. Remove the corresponding entries from `scripts/.be-checks-allowlist.json` in the same MR that lands the retrofit.

**PM revisit deadline (revised):** 2026-07-19 (matches W4.1 allowlist expiry; supersedes the original 2026-06-19 above). When the allowlist expires, CI fails and forces this ADR to be revisited — that's the intentional forcing function.

## Consequences

### Positive
- Single closed list of roles — adding a new role requires an ADR addition.
- FE gate names will match BE token claim strings after gap fix, eliminating "I added a role check but it never matches" bugs.
- Auditors get one place (this matrix) to verify every state-mutation endpoint is gated.

### Negative
- Gap fix requires touching 4+ FE files + 4 BE endpoints + 1 component (RoleGuard).
- Keycloak realm config must be kept in sync with seed roles; Helm chart values updated in `infra/helm/keycloak/`.

### Neutral
- We do NOT introduce row-level / object-level RBAC in this ADR — that's deferred to a future ADR once we have a concrete need (likely tied to multi-tenant cross-tenant data isolation).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Switch FE to BE role strings unilaterally (treat `admin.platform` as legacy and remove) | This IS the chosen action — listed as a gap fix, not an alternative. |
| A2 | Make BE accept both `admin.platform` and `platform.admin` | Worse: doubles the surface area and embeds the typo forever. |
| A3 | Introduce a permission-string layer (`can_publish_workflow`) instead of role checks | Out of scope for this ADR; reasonable future work but premature now (only 5 roles). |
| A4 | Open role list / users-define-own | Rejected: audit + multi-tenant constraints require a closed set. |

## Implementation Tasks

### Backend (`services/api/`, `services/runtime/`)
- `services/api/auth.py:23-52` — Add JSDoc-style docstring quoting this ADR. Document each role's intent inline.
- `services/api/app.py:814,832,925,971` — Add `Depends(current_principal)` to the 4 endpoints currently lacking auth (see Gaps).
- `services/api/app.py:752` — Replace manual `principal.has_any([...])` for WS auth with helper `_require_roles_ws(principal, [...])` that raises a structured close code.
- `services/runtime/policy.py:23-26` — Add comment: "MUST be a subset of HTTP endpoint gates per ADR-0006."

### Frontend (`services/ui/src/`)
- `services/ui/src/hooks/useBuilderRBAC.ts:20-26` — Rename `"admin.platform"` → `"platform.admin"`. Re-evaluate `workflow.publish` / `builder.<dept>` — either add to seed or collapse to existing roles.
- `services/ui/src/components/composite/CommandPalette.tsx:44-47` — Rename `roles: ["admin.platform"]` → `roles: ["platform.admin"]`.
- `services/ui/src/__tests__/CommandPalette.test.tsx:11` — Fixture user.roles update.
- `services/ui/src/pages-next/Login.tsx:82` — Dev hint copy update: list seed usernames, NOT roles (current text is misleading).
- `services/ui/src/components/auth/RoleGuard.tsx` (NEW, W3) — Component `<RoleGuard roles={[...]}>` that reads `api.user()`, checks intersection, redirects on fail. Wrap `/admin/*` routes in `App.tsx`.
- `services/ui/src/App.tsx:63-66` — Wrap admin routes with `<RoleGuard roles={["platform.admin"]}>`.

### Infra (`infra/helm/keycloak/`)
- Realm config — Roles `platform.admin`, `finance.tax_lead`, `finance.operator`, `finance.approver`, `finance.auditor` MUST be declared. Verify Helm values in W3.x deploy stream.

### Documentation
- `docs/conventions/backend-architecture.md` (W2.1) — RBAC section quoting this ADR + full endpoint matrix.
- `docs/conventions/frontend-architecture.md` — Update with `RoleGuard` pattern.

### Tests
- `services/tests/test_rbac_matrix.py` (new, W2.x) — Parametrized: for each `(endpoint, role_combo)` pair, assert 403 vs 200. Source the matrix from this ADR.
- `services/ui/src/__tests__/RoleGuard.test.tsx` (new, W3) — Verifies redirect + render gating.

## Gap closure 2026-05-20

This subsection records the closure of the FE↔BE role reconciliation gap flagged in the two struck-through P1 items above. It is appended by Wave 3 (Stream C, Option C2) of the **Conformance Closure** plan (`docs/plans/rbac-sse-gap-closure-plan.html`, PM-locked 2026-05-20).

**Status field flipped to `Accepted` at P4 (Stream D) on 2026-05-20** — `scripts/.be-checks-allowlist.json` verified empty (entries=[]) and Stream B's SSE handlers landed (see ADR-0005 Gap closure). This subsection records the *FE↔BE role* closure; P4 also closed the BE-auth + SSE gaps.

### What changed (Wave 3 · Stream C · Option C2)

1. **3 new BE roles added to the closed-set inventory:**
   - `workflow.publish` — cross-cutting permission to publish a draft workflow.
   - `builder.finance` — per-department template editing in the Workflow Builder (finance scope).
   - `builder.tax` — per-department template editing (tax scope).

   All 3 are now first-class entries in `services/api/auth.py::VALID_ROLES` (`frozenset[str]`, line 34-45) and `require_role(*allowed)` validates at decorator-construction time (line 286-295) that every string is in the closed set — an unknown role name fails API boot rather than silently 403-ing in prod.

2. **3 new dev seed users** in `SEED_USERS` (`services/api/auth.py:77-99`):
   - `workflow.publisher` → `[workflow.publish]`
   - `builder.finance` → `[builder.finance, workflow.publish]`
   - `builder.tax` → `[builder.tax, workflow.publish]`

   Builder users also carry `workflow.publish` to mirror the realistic department-builder profile (author AND ship templates for your dept).

3. **Keycloak realm-export.json** (`infra/keycloak/realm-export.json`) mirrors the BE catalog:
   - Lines 21-27: 3 new realm role entries.
   - Lines 32-37: 3 matching groups (one per role).
   - Lines 108-141: 3 test users mirroring SEED_USERS.

4. **FE rename `admin.platform` → `platform.admin`** across the 4 legacy call sites:
   - `services/ui/src/hooks/useBuilderRBAC.ts:25` (role check).
   - `services/ui/src/components/composite/CommandPalette.tsx:44-47` (4 admin commands).
   - `services/ui/src/__tests__/CommandPalette.test.tsx:11` (mock user fixture).
   - `services/ui/src/pages-next/Login.tsx:82` dev-hint rotated the legacy seed username out in favour of `workflow.publisher` (one of the new W3 seed users) — making `grep -rn "admin.platform" services/ui/src/` return 0 hits while keeping the dev-hint accurate and surfacing a new W3 profile to UAT.

5. **FE new-role wiring** in `services/ui/src/hooks/useBuilderRBAC.ts`:
   - `canEdit = isAdmin || roles.some(r => r === \`builder.${templateDepartment}\`)`
   - `canPublish = isAdmin || roles.includes("workflow.publish")`

6. **Test guards both directions:**
   - `services/tests/test_endpoint_auth.py::TestWave3RoleExpansion` (5 cases): VALID_ROLES contains the 3 new roles; SEED_USERS covers them; `require_role` rejects unknown role; `require_role` accepts the 3 new roles; login flow returns the expected role claims for each new seed user.
   - `services/ui/src/__tests__/useBuilderRBAC.test.tsx` (8 cases): empty roles → no perms; `platform.admin` → full perms; legacy `admin.platform` → no perms (regression guard against accidental revert); `builder.finance` / `builder.tax` dept scoping; `workflow.publish` alone grants only canPublish; composed builder + publish profile; roles passthrough.

### What did NOT change

- **ADR-0006 Status field** stays `Auto-locked-with-gap` — flipped to `Accepted` at P4 (Stream D).
- **`admin.platform` seed-user key in `SEED_USERS`** (`auth.py:70`) — renaming is the existing **P2** item ("Username `admin.platform` is reverse-ordered…") and intentionally deferred. Non-breaking — login still works via that username, FE no longer has any literal reference to it.
- **`scripts/.be-checks-allowlist.json`** — Stream D retires the remaining entries.

### Verification (Wave 3 exit)

- `pytest services/tests/test_endpoint_auth.py` → 42 passed (5 new in TestWave3RoleExpansion).
- `pytest services/tests/test_sse_streams.py` → 11 passed (Wave 2 regression clean).
- `ruff check services/` → clean.
- `node scripts/check-be-auth.mjs` → clean.
- `cd services/ui && npm run check:fe` → all suites pass including the new `useBuilderRBAC.test.tsx`.
- `grep -rn "admin.platform" services/ui/src/` → 0 hits.
- `grep -rn "platform.admin" services/ui/src/` → 6 hits (hook + 4 palette commands + test mock).

### Wave-1 commit (original BE-auth gap closure — `admin.platform` role + 9 unauth endpoints wired)

- `ed5c516` feat(api): wire auth on 9 unauth endpoints (Stream W1-A)

### Wave-3 commits (chronological)

- `37ede7c` feat(api/auth): add workflow.publish + builder.{finance,tax} roles to closed-set enum
- `82662cd` feat(infra/keycloak): seed workflow.publish + builder.{finance,tax} roles in realm
- `c51723c` refactor(ui/rbac): rename admin.platform → platform.admin to match BE canonical
- `06e1d11` test(api,ui): cover new roles + renamed admin role + regression guards
- `2e51714` docs(adr-0006): close FE↔BE role reconciliation gap
- `0949f4b` docs(design): SDD W3 subsection — Stream C closure
- `3550b00` docs(design): SDD W3-Review subsection — senior review log (Opus 4.7)

## References

- Plan: `docs/plans/roadmap-reset-master-plan.html` §4 row D-006
- Code evidence — BE: `services/api/auth.py:23-242`, `services/api/app.py` (all `require_role` and `Depends(current_principal)` call sites), `services/runtime/policy.py:23-26`, `services/api/routes_notification.py:19`
- Code evidence — FE: `services/ui/src/hooks/useBuilderRBAC.ts:1-28`, `services/ui/src/components/composite/CommandPalette.tsx:44-51`, `services/ui/src/App.tsx:50-67`
- Related ADRs: ADR-0002 (`finance.approver` is the approve role), ADR-0005 (SSE endpoints all use `current_principal` per the table above)

---

## v2 Extension — HR Domain Roles (2026-05-23, WS 2.1)

**Added by:** CASAN Phase 2 WS 2.1 (HR Domain Pack)
**Related ADR:** ADR-0020 (RBAC HR Extension — full rationale)

### New roles added to closed-set inventory

| Role | Description | Seed user |
|------|-------------|-----------|
| `hr.lead` | Senior HR ops — starts workflows, manages templates, approves | `hr.lead` |
| `hr.operator` | HR staff — executes workflows, views reports | `hr.operator` |
| `hr.approver` | HR manager — approves workflow outputs | `hr.approver` |
| `hr.auditor` | Compliance — read-only audit access | `hr.auditor` |

### Updated complete role inventory (v2)

| # | Role | Domain | Level |
|---|------|--------|-------|
| 1 | `platform.admin` | cross-cutting | admin |
| 2 | `finance.tax_lead` | finance | lead |
| 3 | `finance.operator` | finance | operator |
| 4 | `finance.approver` | finance | approver |
| 5 | `finance.auditor` | finance | auditor |
| 6 | `workflow.publish` | cross-cutting | publish |
| 7 | `builder.finance` | builder | dept |
| 8 | `builder.tax` | builder | dept |
| 9 | `hr.lead` | hr | lead |
| 10 | `hr.operator` | hr | operator |
| 11 | `hr.approver` | hr | approver |
| 12 | `hr.auditor` | hr | auditor |

### HR endpoint permission matrix

| Action | hr.lead | hr.operator | hr.approver | hr.auditor | platform.admin |
|--------|---------|-------------|-------------|------------|----------------|
| Start HR workflow | ✅ | ✅ | ❌ | ❌ | ✅ |
| View HR reports | ✅ | ✅ | ✅ | ✅ | ✅ |
| Manage HR templates | ✅ | ❌ | ❌ | ❌ | ✅ |
| Approve HR outputs | ✅ | ❌ | ✅ | ❌ | ✅ |
| View HR audit log | ✅ | ❌ | ❌ | ✅ | ✅ |

### Cross-domain isolation

- HR roles do NOT grant access to finance workflows.
- Finance roles do NOT grant access to HR workflows.
- `platform.admin` retains superset access across all domains.
- HR PII is always redacted (policies r7-r12) before any API response.
