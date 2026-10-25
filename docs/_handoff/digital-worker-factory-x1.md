# digital-worker-factory — slice X1: owner credentials across HO-shared worker instances

> Owner KhoiPD@fpt.com · 2026-10-25 · worktree `tmp/wt-factory-lib` (branch `feat/digital-worker-factory-lib`) · not committed · closes OQ-E3-1 (code side)

## Harness location (§13.1)
**Governance** (who may write a credential/binding in which tenant) + **Observability** (audit names the acting tenant). Security unchanged: the PAT still enters only through `api_credentials.put_api_secret`; credentials, bindings and the vault stay per tenant (the run-time resolver joins credential ⇄ binding on `tenant_id`, untouched). The ONE cross-tenant rule lives in `services/runtime/tools/mcp_credentials_shared.py::may_act_in_tenant`; the routes only ask it.
Template: existing `routes_mcp_credentials` owner/admin split + `routes_mcp_servers` (admin `tenant_id`); family identity = `workers.config_json.pack_ref` written by `workforce_seed/pack_v2.instance_view` / `writers.py`.

## Rule
Caller acts in tenant T ≠ home only if: `mcp.credential.admin` (platform admin or remapped holder), OR
1. caller owns, **in the home tenant**, a worker whose `pack_ref` = (pack_id, canonical worker_id), AND
2. the target instance in T (the given worker; for credential-level calls any instance) has the SAME `pack_ref` family AND `owner_sub` = caller.
A worker without `pack_ref` (every ordinary row) never qualifies ⇒ ordinary tenant isolation unchanged. Refusal = 404 (never confirms existence). Without `tenant` every route behaves exactly as before.

## Files
New: `services/runtime/tools/mcp_credentials_shared.py` (122) · `services/tests/test_x1_shared_credentials.py` (8 tests) · `services/ui-v2/src/components/connections/sharedConnections.test.tsx` (4 tests).
Edited: `services/api/routes_mcp_credentials.py` (400 = budget; `_secret_fields`/`_bind_candidates` moved to the view) · `services/api/_mcp_credentials_view.py` (299: `secret_fields`, `bind_candidates`, `acting_tenant`, `acting_payload`) · `services/runtime/tools/mcp_credentials.py` (writers: optional `acting_tenant` kwarg → audit payload only) · ui-v2 `lib/mcpCredentialsApi.ts`, `pages/MyConnections.tsx`, `components/connections/{ConnectionReadiness,CredentialList,CredentialRegisterForm,WorkflowConnectionsPanel}.tsx`, `connections.test.tsx` (fixture + `undefined` trailing tenant arg) · guides `docs/guide/user-guide.html` (`#my-connections-shared`) + `docs/guide/agentops-user-guide.html` (`#s6b-connections-shared`).

## Contract (additive; no new route)
| Route | New input | New output fields |
|---|---|---|
| `GET /mcp/credentials` | `?tenant=` | `tenant_id: str`, `tenants: str[]` (home first, then tenants of shared families the caller owns) |
| `POST /mcp/credentials` | body `tenant?: str` | — (row `tenant_id` = target) |
| `PUT/DELETE /mcp/credentials/{id}` | `?tenant=` | — |
| `GET /mcp/credentials/workflows/{wf}` | `?tenant=` | `tenant_id` |
| `PUT/DELETE …/workflows/{wf}/usages/{u}` | `?tenant=` | — |
| `GET /mcp/credentials/workers/{wk}` · `PUT …/servers/{s}` | `?tenant=` | `tenant_id`, `instances: [{worker_id, tenant_id}]` (family instances the caller owns; all for admin; `[]` for ordinary workers) |
Audit (`mcp.credential.{registered,rotated,revoked,bound,unbound}`): row `tenant_id` = target; payload gains `acting_tenant` = caller's home tenant ONLY when they differ.
"Same credential in both tenants" = the same PAT registered once per tenant (Portal checkbox **Đăng ký cùng mã cho cả đơn vị …** posts once per tenant) — a single cross-tenant credential row would need the resolver/vault to read across tenants (out of scope, see OQ-X1-1).

## Portal (IA unchanged — no new page/nav)
- **Kết nối của tôi**: picker **Đơn vị** when `tenants.length > 1`; list/register/rotate/revoke act on the picked tenant; register checkbox for the other tenants.
- **Nhân viên số → Kết nối hệ thống**: when `instances` has another tenant, one section per **Đơn vị** (own readiness, own **Gắn cho mọi bước**, and **Gắn từng bước** opening `WorkflowConnectionsPanel` with `tenant` for foreign-tenant workflows — their detail pages are not reachable cross-tenant).

## Tests (real output)
- `test_x1_shared_credentials.py`: owner registers+binds both tenants (+audit `acting_tenant`); owner bulk-binds/unbinds/rotates/revokes in B; non-owner in A → 404 on all 8 cross-tenant calls; non-owner of tenant B → 404; owner still cannot reach an ORDINARY row of B (with or without `tenant`); owner of another family made owner of B's instance → 404; malformed tenant → 404/422; admin reads+binds in any tenant, sees all instances. → `8 passed in 4.38s`.
- Regression (credentials ×7 files, shared instances/RLS `test_dwf_lib_shared_instances`, rbac ×2): `184 passed in 30.27s`. Wire/gate/route/seed suites that bind credentials (15 files + s1_w1_seed + s1c_data_pilot): `130 passed in 80.48s`.
- FE: `npm run check:fe` exit 0; `npm run test` → `164 files / 1429 tests passed`.
- ruff clean on changed .py.

## Red-on-revert
| Revert | Result |
|---|---|
| `may_act_in_tenant` → always `True` | `3 failed, 5 passed` |
| `view.acting_tenant` → always home (old behaviour) | `7 failed, 1 passed` |
| FE `foreignTenant` → `undefined` + worker panel `others = []` | `3 failed, 1 passed` |
All restored (`cmp` identical; reruns green).

## Versions
No dependency added or changed (FastAPI/psycopg/React/TanStack as pinned) — Context7 not needed.

## Autonomous decisions
- Per-tenant credential rows (no shared row), see above.
- Writers keep `is_admin=p.is_admin`: a remapped `mcp.credential.admin` holder who is not platform admin passes the route gate but a writer refuses a non-owner write (fail-closed 403). Default role set is platform.admin only, so no behaviour change today.
- Platform-admin calls WITHOUT `tenant` now also stamp `acting_tenant` when the row is in another tenant (audit only).

## Open questions / new debt (for the orchestrator)
- **OQ-X1-1 (B)**: one credential row usable by both tenants (shared Jira) would need cross-tenant vault/resolver reads; today = register the same PAT per tenant (one consent per tenant).
- **P2 contract**: `contracts/openapi/agentos-core.yaml` (`tag mcp-credentials`) not updated — add `tenant` query/body + `tenant_id`/`tenants`/`instances` fields, then `make contracts-gen` (outside my slice; generated files shared).
- **P3**: "register for all tenants" is sequential, not atomic — a failure in tenant 2 leaves tenant 1 registered (the error names it; the list refreshes).
- **P3**: `routes_mcp_credentials.py` is at the 400-LOC budget exactly — next change must split (e.g. admin routes to their own module).
- Kind E2E not run (Stage rule: no kind).
