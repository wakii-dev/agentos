# D5 Tenant Scope Investigation — pre-Stage 8

> Generated 2026-05-22 by main agent. Reference: `docs/_review/ui-ux-refactor-2026-05-22/decisions.md` D5.

## Question

Does the AgentOps backend (`services/api/`) scope data per tenant?

If yes → tenant switcher should invalidate React Query cache + send `X-Tenant` header (Option B).
If no → tenant switcher is cosmetic only; Option A (ConfirmDialog + banner) is correct.

## Findings

### `services/api/auth.py`

- JWT validation via Keycloak JWKS (prod) or dev HS256 (dev).
- `VALID_ROLES` frozenset is the closed-set role inventory: `platform.admin`, `finance.tax_lead`, `finance.operator`, `finance.approver`, `finance.auditor`, `workflow.publish`, `builder.finance`, `builder.tax`.
- JWT claims contain: `sub`, `email`, `name`, `roles`, `groups`.
- **No tenant claim** in the JWT.
- **No tenant verification** anywhere in the auth dependency.

### `services/api/app.py`

- WebSocket auth uses the same JWT decode path. No tenant.
- Routes are not parameterized by tenant.
- `WORKSPACE_DIR` (`services/api/config.py`) is a single shared filesystem path: `DATA_DIR / "workspaces"`. Not tenant-scoped.

### `services/api/repos/`

- DB queries (Postgres / SQLite via SQLAlchemy) use the `agentops` schema.
- `Run` model has a `workspace` field — this is a filesystem path string, not a tenant id.
- No tenant column on any persisted entity (workflows, runs, approvals, audits, agents, etc.).

### Frontend `services/ui/src/lib/api.ts`

- `call()` helper sends `Authorization: Bearer <token>` only.
- **No `X-Tenant` header** sent.
- The `TenantProvider` (`@/lib/tenant`) only changes the `data-tenant` attribute on `<html>` for CSS rebrand (logo, swatch).

## Conclusion

**Backend has NO tenant scoping.** The `TenantProvider` in the FE is purely cosmetic — it changes brand colors, logos, and labels in the topbar but does NOT filter API data.

If a user clicks the tenant switcher, the API still returns the same data (filtered only by their JWT roles). They would see "Long Châu" branding while looking at FPT Shop data, which is confusing.

## Decision

**Apply Option A** (per D5 fallback in `decisions.md`):

1. **ConfirmDialog on tenant switch**: Title "Đổi tenant branding?" + body "Dữ liệu vẫn theo tài khoản đăng nhập."
2. **Subtle banner in topbar** (`text-tiny text-muted`): "Branding: [tenant]" — clarifies the visual scope.
3. **Do NOT** add `X-Tenant` header to `lib/api.ts`.
4. **Do NOT** invalidate React Query caches on switch (no data context change to invalidate).

## Future work (out of scope this refactor)

If tenant data scoping is required (e.g., FPT Shop and Long Châu run separate workflow catalogs):

1. Add `tenant_id` column to `workflows`, `runs`, `approvals`, `audit_events`, `agents`, etc.
2. Add `tenant` claim to Keycloak JWT (or derive from user's group).
3. Inject tenant filter into all SQLAlchemy queries (preferably via row-level security or query-context decorator).
4. FE adds `X-Tenant` header (or relies on JWT claim).
5. FE invalidates React Query on tenant switch.
6. Tenant switch becomes a different UX (potentially logout/relogin to swap JWT).

Estimate: 1-2 sprints (BE migration + RLS + FE). Roadmap Q3+ if needed.

## Stage 8 implementation guidance

- Sub-agent 8 implements Option A:
  - Wrap tenant switch click handler with `<ConfirmDialog>` (i18n keys `tenant.switch.confirm.{title,body,confirm,cancel}`).
  - Add small banner in AppShell topbar.
  - On confirm: call existing `setTenant()` (cosmetic).
- No `lib/api.ts` change.

---

*Verified 2026-05-22 by main agent. Stage 8 unblocked with Option A.*
