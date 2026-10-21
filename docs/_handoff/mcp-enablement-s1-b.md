# mcp-enablement — S1-B handoff (T-3: R-2 + R-3 · T-9 part: R-11 gateway on kind)

> Spec `docs/specs/mcp-enablement.html` · reads `mcp-enablement-s0-spike.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp` (branch `feat/v3-mcp-enablement`). Nothing committed (orchestrator commits).

## 0. Before coding (rules §13.1)

**Harness components.** R-11 = Security + Governance + Observability (gateway: JWT strict, CEL per-tool RBAC,
passthrough, OTel). R-3 = Tool (one outbound door, one endpoint). R-2 = Tool + Context (ONE catalog that Teach
grounds on and runtime enforces) + Governance (read/write label, fail-safe WRITE, admin override with reason, audit).

**Files I create/edit (nothing else).**

| File | New/Edit | Why |
|---|---|---|
| `infra/helm/agentos-mcp-gateway/{Chart.yaml,values.yaml,values-local.yaml,.helmignore,.gitignore}` | new | R-11 wrapper chart around `agentgateway-standalone` v1.6.0 (ADR-0069 naming) |
| `infra/helm/bootstrap/install-all.sh` | edit | install mocks + gateway on kind (`--kube-context kind-agentos`) |
| `tools/mcp_mock/server.py` | edit | `/mcp` asserts a bearer (passthrough observable) + publishes `readOnlyHint`/`destructiveHint` from the fixture's `effects` |
| `services/api/config_integrations.py` | edit | `AGENTOS_MCP_GATEWAY_URL`, `AGENTOS_MCP_TRANSPORT` (config home) |
| `services/runtime/tools/mcp_wire.py` | new | raw JSON-RPC streamable-HTTP client (MCP 2026-07-28 stateless) over `http_gateway.fetch` |
| `services/runtime/tools/mcp_client_hub.py` | edit | transport switch: `gateway` (tools/call via `mcp_wire`) or `legacy_http` (`POST /tools/{tool}`) |
| `services/runtime/tools/mcp_catalog_sync.py` | new | refresh `tools/list` → `mcp_server_tools` (source) → projection into `ToolRegistry` as `mcp:<server>.<tool>`; overrides; allow-list |
| `services/runtime/tools/mcp_schema_ddl.py` | edit | idempotent `ADD COLUMN IF NOT EXISTS` for source/label/override columns |
| `services/runtime/tools/registry.py` | edit | throttled projection of the MCP source into the ONE registry |
| `services/runtime/tools/mcp_schema.json` | edit | descriptor name pattern admits `mcp:<server>.<tool>` |
| `services/api/routes_mcp_servers.py` | new | admin API (`mcp.admin`, audited) |
| `services/api/permissions.py` · `services/api/app.py` | edit | `mcp.admin` permission (admin floor) · router include |
| `contracts/openapi/agentos-core.yaml` + `contracts/generated/**` | edit/regen | the admin routes |
| `services/tests/test_mcp_wire.py`, `test_mcp_transport_switch.py`, `test_mcp_catalog_sync.py`, `test_routes_mcp_servers.py` | new | red-when-reverted tests |

**Templates (read before writing).** Hub → existing `mcp_client_hub._post_tool_call` + `test_mcp_client_hub.py`
(monkeypatch `http_gateway.fetch` = "one door" proof). Admin route → `routes_admin_flags.py` (cross-tenant target
from the body, `store.audit`, `canonical_errors`). DDL → `mcp_schema_ddl.statements()` (named CHECKs). Chart →
`infra/helm/agentos-edge-gateway` + bootstrap `hlm upgrade --install … -f values -f values-local`.

**Canonical paths reused.** Outbound HTTP only via `tools/http_gateway.fetch` (SSRF pin, cap, redirect reject).
Policy only via `mcp_policy.resolve_tool_policy` (unchanged — S1-A file). Token only via `mcp_user_token`/vault
(unchanged). Catalog only via `ToolRegistry`/`binding.tool_catalog()` (binding.py unchanged — S1-A file).
Cache via `sot_cache`. Config via `config_integrations`.

**Boundary contracts touched.**
1. AgentOS ↔ gateway: JSON-RPC 2.0 over streamable HTTP, MCP 2026-07-28 headers (`MCP-Protocol-Version`,
   `Mcp-Method`, `Mcp-Name`, `Accept: application/json, text/event-stream`, `Authorization: Bearer <user JWT>`);
   response JSON or SSE.
2. gateway ↔ mock: MCP streamable HTTP `/mcp`, bearer passthrough (`backendAuth.passthrough`).
3. gateway tool name `<target>_<tool>` (`prefixMode: always`) ↔ catalog key `mcp:<server>.<tool>` ↔
   `mcp_server_tools(server_key, tool_name)` ↔ `mcp_policy` / S1-A `mcp_gate.db_tool_lookup` (`effects`, `delegation_level`).
4. Admin API ↔ OpenAPI ↔ generated TS/Py clients.

**Coordination with S1-A (files I do NOT touch).** `mcp_policy.py`, `binding.py`, `activities/mcp_call.py`,
skill_types, schemas, activate paths, seed pack. The design keeps the EFFECTIVE label in the existing
`mcp_server_tools.effects` / `delegation_level` columns so S1-A's `mcp_gate.db_tool_lookup` and
`mcp_policy._resolve` enforce admin overrides without any change on their side.

## 1. Result (status at hand-off)

| Deliverable | Status | Evidence |
|---|---|---|
| R-11 gateway chart + kind install | ✅ | `helm upgrade --install agentos-mcp-gateway` rev 1 deployed, pod Running, ClusterIP `agentos-mcp-gateway:80→4000`; base values refuse to render without strict JWT + RBAC rules (`templates/guard.yaml`) |
| R-3 raw MCP client over `http_gateway` + switch | ✅ | `mcp_wire.py`; hub `_dial()`; 20 + 9 unit/contract tests; 8/8 in-cluster proof through the gateway |
| R-2 ONE catalog + admin API + OpenAPI | ✅ | `mcp_catalog_sync.py`, `routes_mcp_servers.py`, 17 + 6 tests, `make contracts-check` OK |
| Golden 2 unchanged | ✅ | 50/50 PASS on kind, `legacy_http`; pods NOT redeployed (see §5) |

## 2. Files

New: `infra/helm/agentos-mcp-gateway/{Chart.yaml,Chart.lock,values.yaml,values-local.yaml,templates/guard.yaml,.gitignore,.helmignore}`,
`services/runtime/tools/mcp_wire.py`, `services/runtime/tools/mcp_catalog_sync.py`, `services/api/routes_mcp_servers.py`,
`services/tests/test_mcp_wire.py`, `test_mcp_transport_switch.py`, `test_mcp_catalog_sync.py`, `test_routes_mcp_servers.py`,
`test_mcp_gateway_kind.py` (skips unless live tokens; run in-cluster with `--noconftest`).

Edited: `services/runtime/tools/{mcp_client_hub.py,mcp_schema_ddl.py,registry.py,mcp_schema.json}`,
`services/api/{config_integrations.py,permissions.py,_app_bootstrap.py}`, `services/tests/{test_rbac_matrix.py,_pg_admin.py}`,
`tools/mcp_mock/server.py`, `infra/helm/bootstrap/install-all.sh` (step 10d), `infra/helm/agentos-{api,worker}/values-local.yaml`
(`AGENTOS_MCP_GATEWAY_URL`), `contracts/openapi/agentos-core.yaml` + `contracts/generated/{python,ts}`.

**app.py budget (orchestrator request):** the router is registered in `_app_bootstrap.include_v3_routers`;
`services/api/app.py` is back to its HEAD content (500 lines, `git diff` empty). Size baseline untouched.

## 3. Contracts (field by field)

- **AgentOS → gateway** (`mcp_wire.build_request`): POST `AGENTOS_MCP_GATEWAY_URL`; headers `Content-Type: application/json`,
  `Accept: application/json, text/event-stream`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method`, `Mcp-Name` (tools/call, ASCII only),
  `Authorization: Bearer <user JWT>`; body `{jsonrpc:"2.0", id:int, method, params:{…, _meta:{io.modelcontextprotocol/protocolVersion,
  …/clientCapabilities, …/clientInfo}}}`. Response JSON or SSE (gateway answers SSE). 401/403 → `reason="auth"`; JSON-RPC error /
  other ≥400 → `"http"`; garbled → `"schema"`. Retry (full-jitter backoff, max 2) only for repeatable requests (tools/list, read tools)
  on transport faults / 502-504; writes never retried.
- **Name mapping:** gateway `<target>_<tool>` (`prefixMode: always`) ↔ catalog `mcp:<server>.<tool>` ↔ `mcp_server_tools(server_key, tool_name)`.
- **Config:** `AGENTOS_MCP_GATEWAY_URL` (no default; gateway mode without it ⇒ `reason="policy"`, never base_url),
  `AGENTOS_MCP_TRANSPORT` ∈ {`legacy_http` (default, migration only), `gateway`}; unknown ⇒ `"policy"`.
- **Source columns** (idempotent `ADD COLUMN IF NOT EXISTS`): `mcp_servers.source`; `mcp_server_tools.{source, label_source,
  annotations, upstream_effects, override_effects, override_delegation_level, override_reason, override_by, override_at, last_seen_at}`.
  `effects`/`delegation_level` stay the EFFECTIVE values ⇒ `mcp_policy` and S1-A `mcp_gate.db_tool_lookup` enforce overrides unchanged.
- **Labels:** `readOnlyHint:true` ⇒ read/L0 (OQ-6); other annotation ⇒ write/L3; none ⇒ write/L3 `label_source=default`.
  Override needs reason ≥5 chars; write cannot go below L3; refresh never clobbers an override; vanished gateway rows → `enabled=false`
  (seed rows never); empty list disables nothing.
- **Registry:** `ToolRegistry.replace_namespace("mcp:", …)`, projected throttled (15 s, + local invalidate on write) only on the
  process singleton and only once static tools exist (fixes a real bug found by test: MCP rows made `binding._registry()` think it was seeded).
  Cross-tenant merge takes the stricter label.
- **Admin API** (`mcp.admin`, admin floor, audited `admin.mcp.{refresh,tool_label,allow_tools}`): `GET /admin/mcp/servers?tenant_id=`,
  `POST /admin/mcp/refresh {tenant_id}` (forwards the admin's own bearer), `PUT /admin/mcp/servers/{server_key}/tools/{tool_name}/label
  {tenant_id, effects?, delegation_level?, reason, clear?}`, `PUT /admin/mcp/servers/{server_key}/allow-tools {tenant_id, tools|null, reason}`.
  Schemas `McpServerList/McpServer/McpTool/McpToolOverride/McpRefreshRequest/McpRefreshReport/McpToolLabelRequest/McpAllowToolsRequest/McpAllowTools`;
  `test_responses_match_the_openapi_contract_field_by_field` compares both sides.

## 4. Real kind output (2026-10-21, in-cluster pod with this tree, real `agentos` realm tokens)

```
tools/list (finance.lead): ['inside_leave_balance', 'inside_manager_of', 'ssc_ticket_create']
no token: 401 authentication failure: no bearer token found
invalid token: auth Cổng MCP từ chối thông tin đăng nhập (HTTP 401).
tools/list (finance.auditor): []
tools/list (finance.approver): ['inside_leave_balance', 'inside_manager_of']
tools/call inside_leave_balance: {'balance_days': 7, 'as_of': '2026-10-16'}
approver -> ssc_ticket_create: http Cổng MCP trả mã lỗi 400.
hub gateway path: {'balance_days': 7, 'as_of': '2026-10-16'} user 65 ms
hub without a user token: auth
refresh report: {'tenant_id': 'mcpproof', 'seen': 3, 'upserted': [3 tools], 'disabled': [], 'skipped': []}
labels: leave_balance/manager_of = ('read','L0','annotation'); ticket_create = ('write','L3','annotation')
8 passed
```
Gateway audit log line: `… jwt.sub=… mcp.method.name=tools/call mcp.target=inside gen_ai.tool.name=leave_balance … user="finance.lead" trace.id=…`.
The mock `/mcp` now refuses calls without a bearer, so the 200 proves `backendAuth.passthrough`.
Side effects on kind: mock image rebuilt + both mocks restarted (counters reset); kind DB got the new columns (idempotent) and
proof rows under tenant `mcpproof` only (fptshop rows untouched).

## 5. Tests run (local, PG 5434, `-n 0`)

test_mcp_wire 20 · test_mcp_transport_switch 9 · test_mcp_catalog_sync 17 · test_routes_mcp_servers 6 · test_mcp_client_hub +
test_mcp_call_activity 28 · test_rbac_matrix 36 — all green. `make contracts-check` OK (run against a temp index; real index untouched).
ruff clean on all touched files.

**Wider regression batch (2026-10-21, after disk fix, PG 5434 `-n 0`)** — `test_mcp_*` (S1-A + S1-B), `test_routes_mcp_servers`,
`test_tool_binding`, `test_workforce_seed_pack`, `test_error_contract_*`, `test_migration_registry_split`, `test_fetch_sources`,
`test_op_family`, `test_routes_teams_activate`, `test_rbac_matrix`, `test_spec_workflow`, `test_skill_types_registry`,
`test_v2_setup_recording_contracts`, `scripts/ci/tests/test_contract_shapes.py`, `test_helm_no_env_endpoints`:
**469 passed, 8 skipped, 4 failed.** All 4 reds reproduce identically on a clean `origin/ci` worktree (`e396bc6`, 4 failed / 43 passed;
worktree removed): 2 already TD-0639 (`test_spec_workflow` divergent-input, `test_v2_setup_recording_contracts`), 2 new ledger row TD-0640
(`test_contract_shapes` WorkflowUpdated ack + exclude-path). Branch adds no net-new failure.

**Size guardrail fixed by split (baseline untouched):** section 4 of `test_api_fetch.py` (build side: `TestBuildApiSkill`,
`TestBuildFromMappedApiSource`) moved to new `services/tests/test_api_fetch_build.py` (84 LOC). `test_api_fetch.py` 1145 → 1063 (ceiling 1144).
Both files: 76 passed (same count as before). `scripts/lint-guardrails.sh` whole-repo: exit 0 (warnings only). ruff clean.

**Golden 2** (`scripts/golden2-leave.sh` run directly — not via `e2e-local.sh`, whose self-heal can roll-restart `agentos-bff` while SSO deploys):
`=== GOLDEN 2 PASS ===`, 50 PASS / 0 FAIL, incl. b14 exactly 1 SSC call + 1 Idempotency-Key, b11 negative branch degraded with 0 writes.
Runs on the pods as deployed (not this tree; nothing deployed), transport `legacy_http`.

## 6. Open items / for other stages

- Gateway answers HTTP 400 ("Unknown tool") for a tool CEL hides from the caller ⇒ hub reason `http`, not `not_permitted`. Mapping it would
  mean matching message text; left as is (ledger candidate).
- ≤2025-11-25 handshake fallback not implemented (fail-loud on -32022 instead).
- Write tools: `Idempotency-Key` is not forwarded on the gateway path (the activity ledger still guarantees one call per run/step).
- Flipping `AGENTOS_MCP_TRANSPORT=gateway` on kind + Golden 2 re-run + api/worker `--helm` redeploy: orchestrator / S3.
- `.gitignore`: `scripts/contracts/node_modules` symlink is not ignored (pattern `node_modules/`); I removed my symlinks after the check.
- ~~Guardrail BLOCK `test_api_fetch.py` 1145 > 1144~~ fixed by split (§5).
- `services/tests/_pg_admin.migration_fingerprint` now also hashes `**/*schema_ddl.py` (a DDL edit there left a stale test template).
- RBAC rules in `values-local.yaml` use `jwt.realm_access.roles` (verified on a kind token); the SSO branch may move roles — revisit at merge.
