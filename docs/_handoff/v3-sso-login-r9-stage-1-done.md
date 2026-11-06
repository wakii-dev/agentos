# v3-sso-login R-9 (#1885) — stage 1 done: core + contract

Spec: `docs/specs/v3-sso-login.html` (R-9, T-10; approved 2026-11-06). Branch `feat/1885-sso-tenant-cookie`.

## Files changed
- `services/runtime/sso_provider_store.py` — entry gains optional `tenant_hint` (`TENANT_HINT_PATTERN = ^[A-Za-z0-9-]{1,64}$`,
  `valid_tenant_hint`, `enabled_tenant_hints`, `KEEP` sentinel for update). Rows saved before R-9 read as `tenant_hint: None`.
- `services/api/routes_admin_sso.py` — `SsoProviderCreate/Patch.tenant_hint` (pattern-checked ⇒ 422); PATCH: omitted = keep,
  explicit `null` = clear (`model_fields_set`). Audit before/after carries it.
- `services/api/routes_auth.py` — `GET /auth/providers` adds root `tenant_hints: {alias: code}` (enabled + set only).
- `contracts/openapi/agentos-core.yaml` — new `TenantHint`; `AuthProviders.tenant_hints` (required);
  `SsoProvider.tenant_hint` (required, nullable); `SsoProviderCreate/Patch.tenant_hint` (optional, nullable).
- `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` — regenerated (TS/PY OpenAPI half; Rust half untouched).
- `services/tests/test_sso_providers.py` — `TestTenantHint` (9 tests) + public shape assertion.

## Contract shape (both sides must match)
```
GET  /auth/providers        → {authority, providers:[{alias,label}], tenant_hints:{<alias>: <code>}}
GET  /admin/sso-providers   → {providers:[{alias,label,enabled,order,tenant_hint:string|null,updated_by,updated_at}], source}
POST /admin/sso-providers   ← {alias,label,enabled?,order?,tenant_hint?:string|null}
PATCH /admin/sso-providers/{alias} ← {label?,enabled?,order?,tenant_hint?:string|null}   (null = clear, omitted = keep)
```

## Verified
- ruff clean; store/patch-model smoke (pattern, legacy row, corrupt row, keep vs clear) OK.
- pytest NOT run yet: needs the EKS Job (kubeconfig `~/.kube/agentos-eks-dev.yaml` missing on this machine).
