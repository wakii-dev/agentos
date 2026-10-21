# mcp-enablement — S2-B handoff (R-12: Portal admin UI "Kết nối hệ thống")

> Spec `docs/specs/mcp-enablement.html` · reads `mcp-enablement-s1-b.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp` (branch `feat/v3-mcp-enablement`). Nothing committed, nothing deployed.

## 0. Before coding (§13.1)

Harness: Governance (labels, delegation level, per-tenant allow-list, kill-switch, audit) + Tool (ONE catalog).
Template: `pages/admin/AdminSettings.tsx` + `components/admin/TenantFlagsPanel.tsx` (tenant picker, TanStack
Query, `adminErrorMessage`, `SavedNote`, alertdialog confirm), `adminUi.tsx` primitives, `AdminFlags.test.tsx`
(vitest mocking the typed client), `e2e/parity.spec.ts` (admin storage state). Backend template: S1-B routes.

## 1. Result

| Deliverable | Status | Evidence |
|---|---|---|
| List servers + tools + gateway state | ✅ | `McpServersPanel` / `McpServerCard` / `McpToolsTable`; vitest |
| Refresh catalog + summary | ✅ | `POST /admin/mcp/refresh`; vitest |
| Add / edit / disable server | ✅ | **backend gap closed** (see §2); vitest + 7 new pytest |
| Show + override read/write label and level (write ≥ L3, clear override) | ✅ | `McpToolLabelForm`; vitest |
| Per-tenant `allowed_tools` | ✅ | `McpToolsTable` allow-list; vitest |
| Nav / IA | ✅ | `ADMIN_SECTIONS` entry `/admin/mcp-servers`, `mcp.admin`; route in `App.tsx`; IA recorded in spec §Design |
| User guides VN + EN | ✅ | `#admin-mcp-servers` / `#s7-mcp` + TOC |
| Playwright spec | ✅ written, ❌ not run | needs deploy + a project in `playwright.config.ts` (S3) |

## 2. Backend gap (patched, small)

The S1-B API had no server create/edit/disable and `McpServer` lacked `base_url`/`timeout_s`. Added:
- `POST /admin/mcp/servers` (201, `McpServerCreateRequest`) and `PATCH /admin/mcp/servers/{server_key}`
  (`McpServerUpdateRequest`, only sent fields change; `enabled:false` = soft kill-switch enforced by `mcp_policy`).
  Reason ≥5 chars, audit `admin.mcp.server_create` / `admin.mcp.server_update`. Existing key → 422 `server_exists`;
  `base_url` must be absolute http(s) without credentials.
- New `services/runtime/tools/mcp_server_admin.py` (write logic; keeps `mcp_catalog_sync.py` ≤500 LOC).
  `mcp_catalog_sync.list_servers` +2 fields. Admin-created rows use `source='seed'` (no CHECK change).
- OpenAPI + `make contracts-gen`; `contracts-check` OK against a temp index (symlinks removed after).

## 3. Files

New: `services/ui-v2/src/lib/mcpAdminApi.ts` (own module, not `api.ts`: 429 LOC would exceed the 500 budget;
same pattern as `adminApi`/`guardApi`), `src/pages/admin/AdminMcpServers.tsx`, `src/pages/admin/mcp/{McpServersPanel,
McpServerCard,McpServerForm,McpToolsTable,McpToolLabelForm,mcpShared}.tsx` + `McpServersPanel.test.tsx` (all ≤154 LOC),
`e2e/mcp-admin.spec.ts`, `services/runtime/tools/mcp_server_admin.py`.
Edited: `src/App.tsx` (route), `src/components/admin/AdminPage.tsx` (one `ADMIN_SECTIONS` line — outside the listed
files, but it is the admin-group SoT), `services/api/routes_mcp_servers.py`, `services/runtime/tools/mcp_catalog_sync.py`
(+2 lines), `services/tests/test_routes_mcp_servers.py`, `contracts/openapi/agentos-core.yaml` + `contracts/generated/**`,
`docs/guide/{user-guide,agentops-user-guide}.html`, spec §Design.
**`lib/nav.ts` NOT changed on purpose:** the sidebar holds one "Quản trị hệ thống" entry; adding a second would break the
AdminPage IA rule. Caveat: a user with `mcp.admin` but without `rbac.admin` sees no sidebar entry (both default to admin roles).

## 4. Tests

- vitest `McpServersPanel.test.tsx` 8/8; full `npm run check:fe` OK; `npm run test` 72 files / 640 passed.
- pytest (PG 5434, `-n 0`): `test_routes_mcp_servers` + `test_mcp_catalog_sync` 30 passed; `test_rbac_matrix` +
  `test_error_contract*` 137 passed. ruff clean; error-contract baseline OK; `lint-guardrails.sh` exit 0; secret-scan CLEAN.

## 5. For S3

- Add project `{ name: "mcp-admin", testMatch: /mcp-admin\.spec\.ts/, dependencies: ["kb-auth"], use: Desktop Chrome }`
  and wire the lane; deploy `api ui-v2` first. The spec is reversible (label override cleared; probe server `e2e-probe`
  on `fptshop` disabled, never deleted).
- Not visually checked in a browser (no deployed backend with these routes).
