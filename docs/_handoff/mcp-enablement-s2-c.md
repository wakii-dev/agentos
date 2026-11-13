# mcp-enablement — S2-C handoff (T-1: R-9 · T-9 part: R-10)

> Spec `docs/specs/mcp-enablement.html` (§Design "R-9 · R-10 … (S2-C)") · reads `-s0-spike.md`, `-s1-b.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. Nothing committed, nothing deployed, no `git stash` used.

## 0. Before coding (rules §13.1)

- **Harness components.** Tool: the tool contract that reaches the ONE catalog. Validation: a deterministic conformance checker.
- **Templates read first.**
  - `tools/mcp_mock/server.py`, `__init__.py`, `fixtures/*.json` (the S1-B mock). Reused: SDK pattern, catalog/fixture shape, bearer wrapper.
  - `services/runtime/tools/mcp_wire.py` (wire headers), `mcp_catalog_sync.py` (label/key projection), `mcp_schema.json`.
  - `infra/helm/agentos-mcp-gateway/values*.yaml` (target and RBAC shape).
- **Boundaries.**
  - server ↔ gateway: MCP 2026-07-28 stateless.
  - gateway ↔ catalog: `<server>_<tool>` → `mcp:<server>.<tool>`; annotations → read/L0 or write/L3.
  - tool error ↔ `mcp_wire.tool_output`.
- **Not touched:** `services/runtime/tools/*` (imported only), `services/runtime/ai/**`, `ui-v2`, guides, TECHDEBT, tracker.

## 1. Result

| Deliverable | Status | Evidence |
|---|---|---|
| R-9 contract doc | ✅ | `docs/conventions/tool-mcp-protocol.md` §"MCP server contract": name mapping table, 11 rules (transport, names, schemas, annotations, auth passthrough/RFC 8693, 10 error codes, results, ops, mock, tests), checker usage |
| R-9 checker | ✅ | `connectors/agentos-mcps-template/conformance/{mcp_conformance.py (runner/CLI), contract_checks.py (pure)}`; stdlib + jsonschema; exit codes 0 = OK, 1 = FAIL, 2 = unreachable; `--strict`, `--probe-writes`, `--call`, `--json` |
| R-10 skeleton | ✅ (code) | `connectors/agentos-mcps-template/`: `sdk/agentos_mcp_sdk/{contract,server,upstream}.py`, `servers/example-hr/{catalog.json,server.py,Dockerfile,requirements*.txt,deploy/gateway-target.yaml,tests/}`, `gateway/openapi-target-example.yaml` (type 1), `CODEOWNERS`, `.gitlab-ci.yml` (changes-only), `pytest.ini`, `README.md` (3 types + "add system X in 8 steps") |
| R-10 acceptance "1 type-1 system through gateway + Inside on mock" | ❌ not in this slice | needs kind deploy (forbidden here); type-1 snippet and the checker are ready for it |
| Spec §Design S2-C section | ✅ | location, template, boundaries, versions, 6 autonomous decisions |

## 2. Verification (real output)

- **Checker vs the S1-B mock** (`python -m tools.mcp_mock.server` run locally, mcp 2.3.0 in a scratch venv):
  - `inside`: 16 pass · 4 warn · 0 fail, exit 0.
  - `ssc --probe-writes`: 8 pass · 4 warn · 0 fail, exit 0.
  - `inside --strict`: exit 1, as expected. The mock deviates: no `WWW-Authenticate`, unknown tool answered with `isError`, no `_meta` error code, `ticket_create` has no `idempotentHint`.
  - Unreachable URL: exit 2.
- **Template tests** (`cd connectors/agentos-mcps-template && pytest`, scratch venv mcp 2.3.0): **14 passed**.
  - Conformance `--strict` passes in both mock and real mode.
  - Token passthrough; 5 status → error-code mappings; GET retried on 503 and PATCH not; invalid arguments never reach upstream; bad upstream output rejected; unknown tool → `-32602`; no bearer → 401.
  - Mutation check (temporary test, removed): dropping `_meta` or the bearer wrapper makes the checker FAIL.
- **Docker:**
  - `docker build -f servers/example-hr/Dockerfile .` succeeds; the build-time catalog/handler gate passes.
  - The container in `--mock` passes the checker `--strict`: 20 pass, 0 warn, 0 fail.
  - The image was removed afterwards.
- **Platform pin** `services/tests/test_mcp_conformance_checker.py`: **28 passed** (PG 5434, `-n 0`).
  - Headers equal `mcp_wire.build_request`.
  - Label and key equal `mcp_catalog_sync.parse_gateway_tool` / `catalog_name` for every mock tool.
  - Projection validates `mcp_schema.json`.
  - 8 contract-break mutations are caught, at both levels.
  - Classification of error shapes; SSE and JSON parse alike.
- `ruff` clean · `secret-scan.sh` on all new files CLEAN · no env reads · every file within its size budget (largest 380 LOC).

## 3. Versions (Context7 `/modelcontextprotocol/python-sdk/v2.3.0` + `pip index versions`, 2026-10-21)

mcp 2.3.0 · starlette 1.9.0 (via mcp) · httpx2 2.15.1 (via mcp; upstream client) · jsonschema 4.26.0 · uvicorn 0.54.0 · prometheus-client 0.26.0 · pytest 9.1.1. The SDK stays in connector images only (TD-0042).

`unverified`:
- exact `backendAuth.oauthTokenExchange` field names (left as a comment; R-6);
- `-` in agentgateway target names.

## 4. Debt to ledger (orchestrator)

1. **P3 — mock.** The S1-B mock (`tools/mcp_mock/server.py`) is not strict-conformant: no `WWW-Authenticate` on 401; unknown tool → `isError` instead of `-32602`; no `_meta["io.agentos/error"]`; SSC `ticket_create` without `idempotentHint`. Align it with the contract (the checker's `--strict` is the test).
2. **P2 — one mock implementation.** The template SDK re-implements the mock's fixture rules for `--mock`. When `agentos-mcps` is created, move `tools/mcp_mock` onto the SDK so only one mock implementation exists.
3. **P2 — hub.** The hub (`mcp_wire.tool_output`) ignores `_meta["io.agentos/error"].code` and `retryable`, so every tool error has reason `http`. Map `upstream_unauthorized` → `auth` and use `retryable`.
4. **P3 — per-server deploy chart.** Not built. The skeleton has only the gateway registration snippet; a generic `agentos-mcp-server` chart is still needed for kind/CI.
5. **P3 — schema copy.** `agentos-mcps` must vendor `mcp_schema.json` (README states it), which leaves a copy that can drift. Add a CI check against agentos.

## 5. Files

- New: `connectors/agentos-mcps-template/**` (20 files), `services/tests/test_mcp_conformance_checker.py`, this handoff.
- Edited: `docs/conventions/tool-mcp-protocol.md` (appended section), `docs/specs/mcp-enablement.html` (§Design: one new h3, inserted before "Technology verification").
