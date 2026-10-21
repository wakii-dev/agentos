# mcp-enablement — S2 integration handoff (IR-1 · IR-2 · mcp-admin Playwright project)

> Spec `docs/specs/mcp-enablement.html` · reads `-s2-a.md`, `-s2-b.md`, `-s2-c.md`, `-s1-b.md` · Owner KhoiPD@fpt.com · 2026-10-21
> Worktree `tmp/wt-mcp`, branch `feat/v3-mcp-enablement`. Nothing committed, nothing deployed, no `git stash`. TECHDEBT, tracker and spec untouched.

## 1. Result

| Item | Status | Evidence |
|---|---|---|
| IR-1: tool intent examples rewritten after every admin catalog write | ✅ | `test_mcp_admin_tool_examples.py` 4 passed; 3 RED with the hook call removed |
| IR-2: `"x-agentos-bind": "initiator"` on the mock fixtures and the pack (in lockstep) | ✅ | `test_mcp_initiator_bind.py` 4 passed; all 4 RED with the annotation removed; `test_mcp_mock_contract` green (fixture == pack) |
| IR-2: contract doc + conformance checker | ✅ | `tool-mcp-protocol.md` rule 3 + checker list; `tool.bind` check; 6 new checker tests (RED without the check); live checker vs mock `inside`: `tool.bind` PASS ×2, 17 pass · 4 warn · 0 fail |
| `mcp-admin` Playwright project | ✅ wired · ❌ not run | `npx playwright test --list --project=mcp-admin` lists 3 tests (only that project picks the spec). Not in `scripts/e2e-local.sh` (S3) |

## 2. IR-1: one post-write hook

- **Where.** `services/runtime/tools/mcp_server_admin.py`:
  - `admin_write(connection, *, tenant_id, write)` runs one write (sync or async `write(conn)`) on its own connection. The write commits and the connection closes.
  - Then it calls `after_admin_write` in a thread, which calls `ai.mcp_tool_examples.refresh_tool_examples_safely(tenant_id=…, connection=store._conn)`.
  - A refused write raises (`CatalogError` / `McpCallError`), so the hook does not run.
- **Routes.** All 5 write routes in `routes_mcp_servers.py` go through `admin_write`: create, edit/disable, refresh, label, allow-tools. No route calls the examples code itself.
- **"Safely" contract (S2-A, confirmed in code and by test).** The hook opens its OWN connection after the admin commit and catches everything. On failure it bumps `agentos_intent_examples_errors_total{stage="tool_refresh"}` and logs an ERROR. The admin write and audit stand; the route returns 200.
  - Note: `refresh_tool_examples` commits its DELETE before re-writing. If it fails mid-way, the tenant can be left with fewer examples. That is S2-A's degrade-to-resolvable design: a pinned label still works.
- **Note for S3.** The existing `test_routes_mcp_servers` tests now also run the real hook. Without an embedder it fails, gets metered and logged, and the tests stay green. On kind the API embedder is real.

## 3. IR-2: `x-agentos-bind`

- **Annotated arguments.** `inside.leave_balance.employee_id`, `inside.manager_of.employee_id`, `ssc.ticket_create.requester`, in both `tools/mcp_mock/fixtures/{inside,ssc}.json` and `workforce_seed/packs/hr-leave-request.json`.
- **How S2-A consumes it** (read, unchanged):
  - `mcp_tool_choice.principal_bound` / `bind_arguments` → `${initiator}` in the step.
  - `intent/plan._tool_schema` leaves the argument out of required/optional. Chat never asks for it, and a value typed in the turn is dropped.
  - `McpToolView.usage` hides it from the model's grounding.
- **Checker** (`connectors/agentos-mcps-template/conformance/contract_checks.py`, new `BIND_KEYWORD`/`BIND_VALUES` + `_check_bindings`): the keyword is accepted on a top-level `"type":"string"` property with value `initiator`. A different value, a non-string type, or the keyword placed at the root or nested is a `tool.bind` FAIL. Tools without the keyword get no check row. Pinned: `checker.BIND_KEYWORD == mcp_tool_choice.BIND_KEYWORD`.
- **Pack.** The annotation goes into `tool_registry` via the pack and into `mcp_server_tools` via gateway refresh. Kind picks it up on the next seed/refresh after deploy (S3).

## 4. Files

- **New:** `services/tests/test_mcp_admin_tool_examples.py`, `services/tests/test_mcp_initiator_bind.py`, this handoff.
- **Edited:**
  - `services/runtime/tools/mcp_server_admin.py` (120 → 149 LOC)
  - `services/api/routes_mcp_servers.py` (247 LOC)
  - `tools/mcp_mock/fixtures/{inside,ssc}.json`
  - `services/runtime/workforce_seed/packs/hr-leave-request.json` (3 properties)
  - `connectors/agentos-mcps-template/conformance/{contract_checks.py (271), mcp_conformance.py (re-export)}`
  - `services/tests/test_mcp_conformance_checker.py` (+6 tests)
  - `docs/conventions/tool-mcp-protocol.md`
  - `services/ui-v2/playwright.config.ts` (+1 project)
  - `services/ui-v2/e2e/mcp-admin.spec.ts` (header comment only)

## 5. Verification (real output)

- **Regression** (PG 5434, `-n 0`, 49 files): the S1-B batch, all `test_mcp_*` (S1 + S2 + new), `test_guard_surfaces`, `test_intent_*` and `scripts/ci/tests/test_helm_no_env_endpoints.py`.
  - **802 passed, 8 skipped, 4 failed.** The 4 failures are exactly the known TD-0639 ×2 and TD-0640 ×2, so there is no net-new failure.
- **Template:** `connectors/agentos-mcps-template` `pytest` in a scratch venv (`requirements-dev.txt`, mcp 2.3.0): 14 passed. Venv removed afterwards.
- **FE:** `npm run check:fe` exit 0 · `npm run test` 72 files / 646 passed.
- **Lint and scans:**
  - ruff clean on every changed `.py`.
  - `scripts/lint-guardrails.sh` (whole repo) exit 0, with no line for any changed file.
  - `secret-scan.sh` on all touched files: CLEAN.

## 6. For the orchestrator / S3

- Spec §Tasks/§Design not edited (single owner). Suggested entries:
  - "IR-1 wired via `mcp_server_admin.admin_write` post-write hook".
  - "R-9 `x-agentos-bind` contract + checker `tool.bind`".
- **S3:**
  - add the `mcp-admin` lane to `e2e-local.sh`;
  - deploy `api worker ui-v2`;
  - re-seed the pack and refresh the catalog so the annotation reaches the DB;
  - run the kind lane "xem số ngày phép còn lại" (R-7).
- **Debt candidates (not ledgered here):**
  - P3: the hook runs the whole tenant's example rewrite on every admin write, including a write that does not change tool visibility (for example a timeout edit). This is cheap now but grows with the catalog.
  - P3: the S2-A note that `refresh_tool_examples` is not atomic: the DELETE is committed before the inserts.
