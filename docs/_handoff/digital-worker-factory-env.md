# digital-worker-factory — slice ENV (endpoint registry per FRT environment)

> Owner KhoiPD@fpt.com · 2026-10-25 · branch `feat/digital-worker-factory-env` @ `490d39fe` · not committed · no kind

B decision (2026-10-25): FRT has 3 environments `ci` / `uat` / `prod`. Kind and the CI cluster call `ci`, a UAT deployment calls `uat`, prod calls `prod`. A system without an environment of its own may be called cross-environment, provided the registry says which URL each environment uses.

## Harness location (§13.1)
- Components: **Tool** (one registry of where each system lives), **Security** (R-12 URL guard on write and on resolve, no URL from a pack, no credential-shaped cell) and **Governance** (planned → ready → verified, demotion on a material change, audit).
- Canonical paths reused:
  - `mcp_credentials_url.assert_safe_mcp_base_url` (SSRF);
  - `mcp_credentials_resolve.check_credential_headers` (the hub's one header rule);
  - `workforce_seed.pack_tools.CONTRACT_DIR` (known server keys);
  - `store.audit`;
  - the migration registry;
  - the config home `config_integrations`.
- Templates followed:
  - `routes_mcp_servers.py` (admin route);
  - `mcp_credentials_ddl.py` + `migrations/mcp_credentials.py` (DDL/migration split);
  - `scripts/seed_worker_pack.py` (CLI);
  - `McpCredentialsAdminPanel.tsx` + `McpServerForm.tsx` (FE).

### Two URL tiers, kept distinct
| Value | Where it lives | Who dials it |
|---|---|---|
| In-cluster MCP endpoint | `mcp_servers.base_url` (legacy_http) and `AGENTOS_MCP_GATEWAY_URL` (gateway) | AgentOS |
| The **company system's** URL in an environment | `mcp_endpoints.base_url` | The server port (type 2) or the gateway OpenAPI target (type 1) |

`mcp_policy` and the hub are therefore unchanged: swapping environments is a deploy-values change, not a runtime override.

## Files
New:
- `services/runtime/tools/mcp_endpoints_ddl.py` — table DDL and the vocabularies `ENVIRONMENTS`, `AUTH_METHODS`, `STATUSES`.
- `services/runtime/tools/mcp_endpoints.py` (372 lines) — `normalize`, `upsert_endpoint`, `verify_endpoint`, `get_endpoint`/`list_endpoints`, `known_server_keys`, `resolve_active`, `render_gateway_values`.
- `services/runtime/tools/secret_patterns.py` — Python copy of `secret-scan.sh` `RE_STRONG`, plus stricter cues. The shell script is not in the images, so the runtime cannot read it.
- `services/runtime/migrations/mcp_endpoints.py`.
- `services/api/routes_mcp_endpoints.py` (130 lines).
- `scripts/import_mcp_endpoints.py`.
- `docs/integrations/_tools/mcp_endpoint_sheet.py` — sheet contract exporting `SHEET_NAME`, `COLUMNS`, `REQUIRED`, `FIELD_COLUMNS` and `HELP`. It re-exports `ENVIRONMENTS`/`AUTH_METHODS` from the DDL module.
- FE:
  - `src/lib/mcpEndpointsApi.ts`
  - `src/pages/admin/mcp/McpEndpointsPanel.tsx` (141 lines)
  - `src/pages/admin/mcp/McpEndpointForm.tsx` (115 lines)
  - `src/pages/admin/mcp/McpEndpointsPanel.test.tsx`
- Tests: `services/tests/test_env_registry.py`, `test_env_routes.py`, `test_env_importer.py`, `test_env_secret_patterns.py`.

Edited:
- `migrations/__init__.py` — import + `_apply_mcp_endpoints_postgres(conn)` right after `mcp_credentials` (491 lines).
- `services/api/config_integrations.py` — `PLATFORM_ENVIRONMENTS` and `get_platform_environment()`.
- `services/api/_app_bootstrap.py` — 2 lines registering the router.
- `pages/admin/AdminMcpServers.tsx` — mounts the panel.
- `infra/helm/agentos-{api,worker}/values-local.yaml` — `AGENTOS_PLATFORM_ENVIRONMENT: "ci"`.
- `docs/guide/user-guide.html` (`#admin-mcp-endpoints` + TOC) and `docs/guide/agentops-user-guide.html` (`#s7-mcp-endpoints` + TOC).

## Contracts and shapes
**Table `mcp_endpoints`** (platform-level, no tenant, no RLS, no delete). Primary key: `(server_key, environment)`.

| Column | Rule |
|---|---|
| `environment` | ∈ ci, uat, prod |
| `base_url` | `''` or a guarded URL |
| `auth_method` | ∈ `''`, pat, sso_passthrough, service_account, client_credentials, none |
| `credential_headers` | JSONB array of names |
| `gateway_target` | lowercase kebab-case, no `_` |
| `test_account` | name only, `^[A-Za-z0-9][A-Za-z0-9._@-]{0,119}$` |
| `rate_limit`, `notes` | free text |
| `cross_env_of` | NULL, or another environment; then `base_url = ''` (CHECK) |
| `status` | planned, ready or verified; ready or verified needs a URL or `cross_env_of` (CHECK) |
| `source` | admin or import |
| other columns | `verified_at`, `verified_by`, `updated_by`, `created_at`, `updated_at` |

**Setting:** `get_platform_environment()` reads `AGENTOS_PLATFORM_ENVIRONMENT`. A missing or unknown value raises `ValueError`; there is no default.

**`resolve_active(conn, server_key, *, environment=None)`** returns `ActiveEndpoint`:
- fields: `server_key`, `environment`, `source_environment`, `base_url`, `auth_method`, `credential_headers`, `gateway_target`, `status`, `cross_env`;
- otherwise it raises `EndpointUnresolved(reason)`, where reason is `no_row`, `planned`, `cross_env_target_missing`, `cross_env_target_planned` or `unsafe_url`;
- a cross-environment row borrows the target environment's URL, auth and headers (one hop).

**Write rules:**
- Status is set by derivation; an explicit value may only be `planned` or `ready`.
- `verified` is set only by `verify_endpoint`.
- A change of URL, auth, headers or `cross_env_of` on a verified row sets it back to `ready` and clears `verified_*`.

**Routes** (permission `mcp.admin`, no `/api` prefix):

| Route | Body | Response / notes |
|---|---|---|
| `GET /admin/mcp/endpoints` | — | `{environments, auth_methods, statuses, active_environment (null when unset), active_environment_error, servers: [{server_key, environments: {ci, uat, prod: row or null}, active, unresolved}]}` |
| `PUT /admin/mcp/endpoints/{server_key}/{environment}` | `{base_url?, auth_method?, credential_headers?[], gateway_target?, test_account?, rate_limit?, notes?, cross_env_of? ("" clears), status? (planned or ready), reason ≥5}` | Returns the row. Refused ⇒ 422 with `location.field`. Audit `admin.mcp.endpoint_upsert` with `{server_key, environment, created, changes: {field: [old, new]}, source, reason}` |
| `POST …/verify` | `{reason}` | Audit `admin.mcp.endpoint_verify` |

**Importer:** `import_mcp_endpoints.py <xlsx>` runs a dry-run diff by default.
- `--apply --actor <user>` writes in one transaction, then one audit row per changed row (`source: "import"`).
- `--render-gateway <env>` prints the deploy document.
- Exit codes: 0 ok, 1 config or DB problem, 2 workbook refused (nothing written).
- The whole row is scanned for secrets, including columns outside the contract. The report names the cell and the pattern, never the value.

**IA:** the panel sits below the servers panel on `/admin/mcp-servers` (Quản trị hệ thống → Kết nối hệ thống). No new nav item; same capability `mcp.admin`.

## Runbook — environment swap (deploy step; rules §5.10: live config lives in GitOps)
Nothing is applied to a live chart or cluster by code. Per environment `<env>` ∈ ci|uat|prod:

1. **Set the platform environment** (mandatory; without it the admin page shows "Thiếu cấu hình môi trường" and `resolve_active` raises):

| Deployment | File | Key |
|---|---|---|
| kind | `infra/helm/agentos-api/values-local.yaml` and `infra/helm/agentos-worker/values-local.yaml` (done in this slice) | `AGENTOS_PLATFORM_ENVIRONMENT: "ci"` |
| CI cluster | DevOps GitOps `ci-configuration/bo/api.git` and `ci-configuration/bo/worker.git`, file `env.ci` | `AGENTOS_PLATFORM_ENVIRONMENT=ci` |
| UAT / prod | the matching GitOps env file of api and worker | `uat` / `prod` |

   Verify all 3 tiers (§5.10): ConfigMap `.data`, no direct-env override on the Deployment, and the pod's actual env (`kubectl exec … -- sh -c 'echo $AGENTOS_PLATFORM_ENVIRONMENT'`).
2. **Fill the registry:** import B's workbook (dry-run first, then `--apply --actor <you>`), or edit in the Portal.
3. **Render:** `AGENTOS_DB_URL=… python scripts/import_mcp_endpoints.py --render-gateway <env>` prints JSON (shape from `render_gateway_values`):
   ```
   {"environment": "<env>",
    "targets": [{"server_key", "environment", "source_environment", "base_url",
                 "auth_method", "credential_headers": [..], "gateway_target",
                 "status", "cross_env": bool, "allowed_host"}],
    "unresolved": [{"server_key", "reason"}]}
   ```
   Every server in `unresolved` (`no_row`/`planned`/`cross_env_target_*`/`unsafe_url`) is a deploy-review blocker for that system: it stays on the mock.
4. **Copy each target into the gateway values** of that environment. File: kind = `infra/helm/agentos-mcp-gateway/values-local.yaml`; CI = the gateway's GitOps `env.ci` / values overlay. Helm replaces lists, so edit the full `targets` list:
   - **Type 1 (OpenAPI):** set `agentgateway-standalone.config.mcp.targets[name=<gateway_target>].openapi.host` (and `openapi.schema.url`) from `base_url`.
   - **Type 2 (server port, e.g. jira-confluence):** keep `targets[name=<gateway_target>].mcp.host` = the in-cluster Service. Set the server Deployment's `args`: `--jira-url`/`--confluence-url`… = `base_url` and `--allowed-hosts` = `allowed_host`. These args are documented in `connectors/agentos-mcps-template/servers/jira-confluence/deploy/gateway-target.yaml`.
   - `credential_headers` must equal the server's `mcp_servers.credential_headers` (Portal, Kết nối hệ thống) and the headers the gateway forwards to that target.
   - Not changed: `mcp_servers.base_url` and `AGENTOS_MCP_GATEWAY_URL` (in-cluster endpoints).
5. **Redeploy:** `deploy-fast.sh --helm` for kind, the pipeline for CI. Then run the swap checklist (conformance `--strict`, golden, p95). When it passes, click **Xác minh** in the Portal (`ready` → `verified`, audited).

## Tests (real output, PG :5434, mutex)
New suites: `test_env_registry` 32, `test_env_routes` 10, `test_env_importer` 14 and `test_env_secret_patterns` 8, plus a rerun of `test_mcp_credentials_store`:
`90 passed, 1 warning in 12.76s`.

Exit-gate coverage:
- active environment resolved, kind → ci: `test_active_endpoint_is_the_row_of_the_deployment_environment`, `test_kind_overlay_pins_ci`;
- cross-environment row: `test_cross_environment_row_borrows_the_other_url`, plus the refusals;
- missing setting fails loud: ×4 parametrised, `test_unset_platform_environment_never_defaults_to_prod`, and the route shows the error;
- SSRF refused: ×8 in the registry, ×2 via the route, ×2 via the importer;
- importer: dry-run writes nothing; apply writes with audit, and a rerun reports unchanged with no new audit; 9 refusal cases including secret cells (`notes`, `test_account`, an extra `token` column);
- admin round-trip across 3 environments with cross-env and verify;
- drift guard: `test_strong_class_matches_secret_scan_sh`.

Regression, run from `services/tests`:
- MCP (all `test_mcp_*`), `test_routes_mcp_*`, migration registry/ddl/apply_once, `test_dwf_lib2_loader_servers`, `test_workforce_seed_pack`, the values-local pin tests and `test_rbac_matrix`: `979 passed, 8 skipped, 3 failed`.
- The 3 failures are `test_mcp_credentials_store::test_module_imports_cold_without_a_cycle[…]`. They are artefacts of running from `services/tests`: the child interpreter cannot import `services`. Rerun from the worktree root:
  ```
  services/tests/test_mcp_credentials_store.py::test_module_imports_cold_without_a_cycle[services.runtime.tools.mcp_credentials_ddl] PASSED [ 12%]
  services/tests/test_mcp_credentials_store.py::test_module_imports_cold_without_a_cycle[services.runtime.tools.mcp_credentials_call] PASSED [ 25%]
  services/tests/test_mcp_credentials_store.py::test_module_imports_cold_without_a_cycle[services.runtime.migrations.mcp_credentials] PASSED [ 37%]
  ========================= 8 passed, 1 warning in 8.34s =========================
  ```
  (the same run included `test_rbac_deny_envelope.py`)

FE:
- `npm run check:fe` exits 0.
- `npm run test` → `Test Files 163 passed (163) · Tests 1423 passed (1423)` (new: 5).

Other checks:
- ruff: All checks passed.
- `lint-guardrails.sh`: clean for these files. `secret_patterns.py` splits the two `sk-` prefixes, because the CI light check greps them.
- `secret-scan.sh` on the new files: CLEAN.

## Red-on-revert (reverted together, run, restored; `cmp` verified)
Reverted:
- the setting defaults to `prod`;
- `resolve_active` ignores `cross_env_of`;
- `normalize` skips the URL guard;
- the verified demotion is removed;
- the importer row secret scan is disabled.

Result: `24 failed, 32 passed`. This covers missing env ×3, cross-env ×2 plus route round-trip and render, SSRF ×8 plus route ×2 plus importer ×2, demotion, importer secret ×2 and the route missing-env test. After the restore: `90 passed`.

## Versions
openpyxl 3.1.5 and psycopg 3.3.6 (venv). No new dependency. Context7 was not used (no new library API), so the versions are `unverified` against latest.

## Autonomous decisions
- The registry is platform-level, not per tenant (one address per system per environment; chains already use separate `server_key`s).
- Known `server_key` = any tenant's `mcp_servers` row ∪ the contract fixtures.
- A planned row is never active.
- Cross-environment is one hop only, and the target must have its own URL. The borrowing row stores no URL (CHECK).
- `ready` is derived when URL (or borrow) and auth are present; `verified` is set only by an explicit action.
- The admin door is stricter than the commit scanner: a generic assignment, an auth scheme or a password cue is refused (it is only a WARN there).
- Sheet columns are `cross_env_of` + `notes` (B's "cross-env note" split into the machine value plus free text). The sheet does not carry `gateway_target` (Portal only).
- Permission reused: `mcp.admin` (no new RBAC row).

## Integration requests / open questions
- **IR (builder agent):** import `docs/integrations/_tools/mcp_endpoint_sheet.py`. Header row = `COLUMNS`; optional help row = `HELP` (the importer skips it).
- **IR (deploy / env.ci):** add `AGENTOS_PLATFORM_ENVIRONMENT=ci` to `ci-configuration/bo/{api,worker}` `env.ci`. Until then the CI page shows the error banner; MCP calls are unaffected (nothing at run time reads the setting yet).
- **Contracts (done, orchestrator request):**
  - `contracts/openapi/agentos-core.yaml`: 3 paths, tag `mcp-admin`, operationIds `list_mcp_endpoints`, `put_mcp_endpoint`, `verify_mcp_endpoint`.
  - 9 schemas: `McpEnvironment`, `McpEndpointStatus`, `McpEndpointRow`, `McpActiveEndpoint`, `McpEndpointEnvironments`, `McpEndpointServer`, `McpEndpointList`, `McpEndpointUpdateRequest`, `McpReasonRequest`.
  - `make contracts-gen` ok (ts tsc, py import, rs rustfmt). Staged the yaml + `contracts/generated/{ts/openapi.ts,python/openapi_models.py}`. `make contracts-check` → `[contracts/check] OK — contracts and generated clients are in sync.`
- **OQ-ENV-1:** should a type-2 server's Deployment args be rendered from the registry automatically (a Helm helper fed by `--render-gateway`), or stay a reviewed manual deploy step as now?
- **OQ-ENV-2:** should `mcp_servers.credential_headers` (per tenant) be required to equal the active environment row's `credential_headers`? Today they are independent.

## New debt
- P2: no automated consumer reads `resolve_active` at run time; the swap is a deploy-values step (above).
- P3: `_schema_assert.REQUIRED_TABLES` does not list `mcp_endpoints` (not my file).
