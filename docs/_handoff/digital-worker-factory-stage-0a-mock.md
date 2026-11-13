# digital-worker-factory — Stage 0A · slice A-mock (mcp-enabler T-1, T-2)

> Date 2026-10-24 · branch `feat/digital-worker-factory` · worktree `tmp/wt-factory` · nothing committed, nothing deployed.

## Location (§13.1)
Harness component **Tool** (registry peer for every internal system) + **Validation** (fixture contract fail-loud). Template: the existing `tools/mcp_mock` (Inside/SSC) and `connectors/agentos-mcps-template` (contract + conformance). Canonical path kept: ONE mock framework, ONE call path (`run_call`) for both transports. No per-server Python.

## Files changed
| File | Change |
|---|---|
| `tools/mcp_mock/__init__.py` | per-server `MockState(server_key)` (refuses another server's mode), write ledger + `audit_ref`, idempotency map **scoped per tool**, `run_call` / `CallOutcome` (shared by `/mcp` and `/tools`), `wire_tools`, `validate_server` |
| `tools/mcp_mock/contract.py` (new) | `validate_fixture` (names, effects, idempotency, level, closed input, valid schemas, `fixtures.default`, every canned answer valid vs `output_schema`, `check_*` ⇒ read, declared `off_contract_modes`), `tool_annotations` (= template SDK rule), `wire_tool` |
| `tools/mcp_mock/server.py` | `--server all` (every fixture under `/<key>/…`, sub-app lifespans in one root lifespan, state per server, root `/healthz` + `/__stats`); unknown tool → JSON-RPC -32602; bad args → `isError` + `_meta["io.agentos/error"].code=invalid_arguments`; 401 + `WWW-Authenticate: Bearer`; full annotations; write `_meta["io.agentos/audit-ref"]` / `X-Mock-Audit-Ref`; selftest runs the contract check + builds the all-app |
| `tools/mcp_mock/Dockerfile` | comments only (COPY already picks up `contract.py`) |
| `tools/mcp_mock/fixtures/*.json` | **31 new** files + Inside (+8 tools) and SSC (+3 tools) appended. Existing tools are unchanged; `inside.manager_of` gets `"off_contract_modes": ["__unknown__"]` (its deliberately schema-violating mode is now declared) |
| `infra/kind/mcp-mocks.yaml` | + Deployment/Service `mcp-mock` (`--server all`, 1 replica, ClusterIP, no Ingress); Golden-2 `mcp-mock-inside`/`-ssc` kept |
| `infra/helm/agentos-mcp-gateway/values-local.yaml` | (the real chart path) + 32 targets `http://mcp-mock.agentos.svc.cluster.local:8000/<key>/mcp`, `backendAuth.passthrough`. Includes `jira-confluence` (A-port's T-3 "target local trỏ mock trước"). **No new RBAC rule.** |
| `services/tests/test_mcp_mock_contract.py` | + generic tests over every fixture (T-1 acceptance) |
| `services/tests/test_mcp_mock_catalog.py` (new) | bindings ⇒ fixtures, catalog ⇒ fixtures, RSA common identical, PII shapes, manifest, gateway targets, fixture = template `catalog.json` |
| `services/tests/test_mcp_conformance_checker.py` | **outside my list, minimal:** `_wire_tools` now = `mcp_mock.wire_tools` (the old hand-built annotations made every new write tool a WARN). `test_mock_tools_have_no_fail` → `test_mock_tools_pass_strict` (the known strict gap is closed) |

Fixtures were authored by a scratch generator (not tracked). It takes `effects` and `delegation_level` from `dwf_catalog.py`; new write tools use `idempotency: run_step`.

## Contracts / shapes
- **Fixture** (= template `catalog.json`, R-2): `server_key`, `display_name`, `tools[]{name, description, effects, delegation_level, idempotency, input_schema(closed), output_schema, fixtures{default,…modes}, fixture_by_argument, fixture_overrides, off_contract_modes?}`. Alternatives like "a | b" become `anyOf:[{required:[a]},{required:[b]}]`. Data is synthetic: phones `090****123`, codes `*-MOCK-*`, mail `@mock.example`, refs `minio://mock/…`.
- **`run_call` → `CallOutcome{output, replayed, audit_ref}`**:
  - Read, including a `check_*` dry run: counter +1. No ledger entry, no idempotency record, `audit_ref=None`.
  - Write: `audit_ref = AUD-MOCK-<server>-<tool>-NNNNNN`. It is written into the output only if `output_schema.properties` has `audit_ref` (grant_user_access, update_customer, grant_permission).
  - Same key + same tool ⇒ the same output and `audit_ref`, the counter stays, no second ledger entry.
- **`/__stats`**: `{calls, modes, idempotency_keys, writes[{tool, audit_ref, idempotency_key: bool}]}`. `writes` is the only new field, so the golden2 readers keep working.
- **all-mode routes**: `/<key>/{mcp,tools/{tool},__stats,__fixture,__reset,healthz}` · `/healthz` · `/__stats` (dict per server).
- **Idempotency key on the MCP wire**: `params._meta["io.agentos/idempotency-key"]`. Over HTTP it is the `Idempotency-Key` header, as before.

## Tests (real output)
- `pytest test_mcp_mock_contract.py test_mcp_mock_catalog.py test_mcp_conformance_checker.py -n 0` → **`417 passed in 25.08s`** (PG :5434, under the lock).
- `test_mcp_initiator_bind.py test_mcp_transport_switch.py` (other consumers) → `16 passed`.
- Docker `mcp-mock:dev` with the tools mounted, `--network none`, `--selftest` → `selftest OK: all — 34 servers in one process`.
- Live `--server all` on localhost, running `conformance/mcp_conformance.py --strict --probe-writes` against every `/<key>/mcp`: **34/34 rc=0, 0 non-PASS**.
- Live sweep over `/mcp`: 93/93 non-Jira tools return a result that validates against `outputSchema`, and every write carries an audit ref. The Jira misses came only from my naive argument synthesizer; the pytest synthesizer covers Jira.
- Idempotency replay gives the same audit_ref with calls=1. A dry run gives calls=1, writes=[], keys=[]. A cross-server `__fixture` → 422. Unauthenticated → 401 + `Bearer realm="mcp"`.
- Single-server `--server ssc` (Golden 2): two `ticket_create` calls with the same key gave `calls=1`, `idempotency_keys=["GK1"]` and `X-Mock-Replayed: 1`. Strict conformance `34 pass · 0 warn · 0 fail`.
- `scripts/secret-scan.sh tools/mcp_mock/fixtures/*.json` → **CLEAN** (BLOCK=0 WARN=0 INFO=0). The changed .py/.yaml files are also CLEAN. `ruff check` passes on every changed .py file.

## Red-on-revert (each reverted, run, restored → 417 green again)
1. Removing `rsa-ecom.get_voucher_state` turns `test_every_bound_tool_has_a_fixture[rsa-ecom-get_voucher_state]` and `…catalog_governance[rsa-ecom]` red.
2. Keying the idempotency map by the raw key turns `test_an_idempotency_key_is_scoped_to_its_tool` red.
3. Sending reads through the write path turns `test_a_dry_run_never_mutates[×2]` red.
4. Dropping `idempotentHint` turns `test_mock_tools_pass_strict` red (15 failed).

## Versions
- Verified by running them in the existing `mcp-mock:dev` image: mcp 2.3.0 (`MCPError`, `INVALID_PARAMS`, `CallToolResult(_meta=…)`), starlette 1.9.0 (`router.lifespan_context`).
- jsonschema / pyyaml 6.0.3 come from the services venv.
- Context7 / `pip index` were **not** queried (no network in this slice), so whether these are the latest versions is `unverified`. No dependency changed.

## Open questions / new debt
- **OQ (RBAC):** the gateway exposes the 32 shared-mock targets **only to `platform.admin`**, which covers the catalog refresh. Non-admin runs through the gateway are filtered until someone decides per-system role rules. This is coupled with A-cred / B-gate (`skill_owner_secret`).
- **Note for orchestrator:** in A-port's `jira-confluence.json`, `jira_add_comment`, `jira_create_issue` and `add_attachment` are **L3**, while the catalog says **L2**. My rule only requires a level **≥** the catalog's (stricter is fail-safe), so it passes. Decide which is canonical and align `dwf_catalog.py` or the fixture.
- **Debt P3:** Golden 2 still uses the legacy `mcp-mock-inside`/`-ssc` Deployments and targets. Move it to `mcp-mock` and then drop them.
- **Debt P3:** new write tools are declared `run_step`, which is conservative. The mock honours keys anyway. When a system is swapped to the real server, confirm upstream key support before declaring `key`, and add that to the swap checklist (OQ-1).
- **Not done here:** spec §Tasks T-1/T-2 status, tracker and the protocol doc are not updated; the orchestrator owns those files. The image needs a rebuild, and kind apply + gateway "Làm mới" are Stage-cuối E2E.
- **Disclosure:** I ran `kubectl apply --dry-run=client` once to validate the manifest. It does read-only API discovery against the current kube context. Nothing was applied, and kind was not otherwise used.

## Follow-up 2026-10-24 — levels and annotations come from `dwf_catalog` (orchestrator request)
This section supersedes the "level ≥ catalog" rule and the jira L2/L3 note above.

- **Fixtures:** every tool in all 34 files now DECLARES `annotations`. Jira is included: `tools/mcp_mock/fixtures/jira-confluence.json` and `connectors/.../jira-confluence/catalog.json` were both edited and are still byte-equal.
  - Reads: `readOnly: true`, `destructive: false`.
  - L0–L2 writes: `readOnly: false`, `destructive: false`. These are jira_add_comment, add_attachment, jira_create_issue, send_mail and send_employee_message.
  - L3/L4 writes: `destructive: true`.
  - All tools: `idempotentHint` = read or `idempotency == "key"`; `openWorldHint: true`.
- **Validation:** `tools/mcp_mock/contract.expected_annotations` is the rule. `validate_fixture` requires the declared hints to equal it, and the mock serves the declared ones.
- **`dwf_catalog.py` (minimal edit):** `inside.leave_balance` and `inside.manager_of` go L0 → **L1**, the level the shipped pack `hr-leave-request.json` declares. This makes catalog = fixture = pack exact. The alternative is to change the pack to L0; that is B's call.
- **SDK `agentos_mcp_sdk/contract.py` (outside my list, additive):**
  - `load_catalog` reads optional `annotations`: exactly the 4 hints as booleans, with `readOnlyHint` = effects.
  - `ToolSpec.annotations()` returns them. Without them it falls back to the old rule.
  - Effect: the real jira-confluence server serves `destructiveHint: false` for its L2 writes.
- **Tests:**
  - `test_mcp_mock_catalog.py::test_every_catalog_tool_is_served_with_the_catalog_governance` now checks, per tool, EXACT effects + level + declared and served annotations. The expected hints are restated in the test, not imported from the mock.
  - New `test_every_fixture_tool_is_in_the_catalog`: the set of fixture tools missing from the catalog must equal the onboarding-lane pair.
  - Contract-break cases added: wrong `destructiveHint`, missing `annotations`.
- **Red-on-revert:**
  - `mail.send_mail` L2→L3: 1 failed.
  - `destructiveHint: true` on an L2 write: 1 failed.
  - Mock rule changed to destructive=not read: `test_every_fixture_meets_the_contract` 3 failed (jira-confluence, mail, long-chill).
  - All restored.
- **Runs:**
  - Mock + conformance + bind + transport suites: **436 passed**.
  - Docker `--selftest`: all 34 OK.
  - Live `--server all` `--strict --probe-writes`: **0 fails / 34**. `mail` serves `send_mail` with `destructiveHint: false`.
  - Template tests in an offline uv venv: jira-confluence **43 passed** (A-port's level test included), example-hr **14 passed**. They must run as separate commands, because the two `server.py` modules collide in one pytest run; that is a harness quirk, not a regression.
- **`pack_lint.py drafts/*.json --json`:**
  - 32 `loader` findings. **4 are `ERR_MCP_APPROVAL_REQUIRED`**, all on `jira_add_comment`, which the gate still treats as L3. The other 28 are `TODO_AUTHOR` placeholders in skill_spec.
  - Root cause, not in my files: `services/runtime/workforce_seed/pack_tools._from_contract` does not copy `annotations`, and `loader._pack_tool` does not pass `destructive`. So the gate defaults to destructive=True.
  - Fix, for the owner of those files (uncommitted work by another agent): carry `annotations` through, then set `destructive = mcp_catalog_levels.is_destructive(annotations)`.
  - Other findings: rai 8, mcp_tools 19 (TODO args), intent 136, golden 68, skill_ref 174, todo 440.
