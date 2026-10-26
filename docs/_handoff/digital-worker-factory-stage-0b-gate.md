# digital-worker-factory — Stage 0B · slice B-gate (mcp-enabler T-6, factory T-7 + carried items)

> Owner KhoiPD@fpt.com · 2026-10-24 · branch `feat/digital-worker-factory` · not committed.

## Harness location
Governance (one readiness rule in front of every door, fail-closed) · Security (unattended owner calls: service identity to the gateway only, PAT only in the per-usage header) · Observability (`agentos_factory_*`, refusal audit with requester + acting_as). The rule is still A-cred's `mcp_credentials_resolve.missing_credentials`; the door is A-lib's `set_published`.

## Files
New: `services/runtime/tools/mcp_credential_gate.py` (gate + `mcp_credential` hook, `assert_run_ready`, `acting_identity`), `tools/mcp_gateway_identity.py` (OQ-A), `tools/mcp_catalog_levels.py` (level/label helpers split out of `mcp_catalog_sync`, which re-exports them; 497 ≤ 500), `services/runtime/factory_metrics.py`, tests `services/tests/_dwf_gate_support.py`, `test_dwf_gate_{doors,runs,activate,identity,levels}.py`.
Edited (mine): `tools/mcp_catalog_sync.py`, `tools/mcp_client_hub.py` (owner branch → `owner_identity`, still 500), `activities/mcp_call.py`, `intent/dispatch.py`, `api/_workflows_lifecycle_routes.py`, `api/routes_teach.py`, `infra/helm/agentos-mcp-gateway/{values-local.yaml,templates/guard.yaml}`.
Small edits outside my list (please review):
- `tools/mcp_policy.py`, `tools/mcp_gate.py`, `tools/binding.py` — one level function, on the orchestrator's instruction.
- `workflow_versions/published.py` — `set_published` lazy-loads the gate (`_load_default_hooks`). This is the boot point: api, worker and seed CLIs all publish only through the gate, so no `worker.py`/`app.py` line is needed. An import error propagates, so nothing publishes ungated.
- `schedule_identity.py` — the scheduled-run door. `workflow.create_scheduled_run` calls it, so `workflow.py` is untouched.
- `api/_chat_dispatch.py` — `CredentialNotReady` maps to a 409 problem. Before this it fell into the 503 "queue down" path.
- `tools/mcp_credentials_resolve.py` — `RESERVED_HEADERS` += `x-agentos-acting-as`.
- Test doubles: `test_activate_flow.py`, `test_group_key_reconcile.py` (`_FakeCursor.fetchone → None`). In `test_mcp_credentials_call.py`, the gateway test now asserts the service JWT, per the OQ-A design.

## Contracts
- **`CredentialNotReady(Exception)`**: `.missing = [{usage_id, server_key, skill_id, reason, message}]` and `.workflow_id`. `str(exc)` joins the sentences, which name the skill and the system. `reason` is one of A-cred's `USAGE_REASONS`, or `mcp_step_invalid` (the MCP step does not compile).
- **Publish door**: hook `mcp_credential` raises `PublishRefused("mcp_credential", <sentences>)` and the row keeps its status.
  - It reads the definition from `ctx.definition`, else the version row, else `workflows.definition_json`, through the caller's cursor.
  - A definition with no MCP usage runs no query.
  - A NULL tenant is skipped (it has no owner-secret servers).
- **`assert_run_ready(store_or_conn, *, tenant_id, workflow_id, definition=None)`** (run doors):
  - A tenant-less run with MCP usages is refused.
  - A tenant-less run with no MCP usages passes.
- **HTTP**:
  - Unarchive and restore → **409** `{"detail": "publish refused (mcp_credential): <sentences>"}`.
  - `/teach/{sid}/activate` → **409** `RESOURCE_CONFLICT` problem with `reason`.
  - Chat confirm → **409** `RESOURCE_CONFLICT` with `extensions.reason="credential_not_ready"` and `missing`.
  - Schedule firing → non-retryable `ApplicationError(type="CredentialNotReady")`, raised before `create_run`.
- **OQ-A — gateway path, every trigger**: a `skill_owner_secret` call sends:
  - `Authorization: Bearer <agentos-runtime-<tenant> client-credentials JWT>`;
  - the per-usage PAT header(s);
  - `X-AgentOS-Acting-As: <owner sub>`.
  The requester's JWT is never used for an owner call. The binding is checked before the token is minted, and a failed mint is `reason="auth"` with no outbound call. `legacy_http` is unchanged.
  - Gateway rule: `mcp.tool.target == "jira-confluence" && jwt.azp in ["agentos-runtime-fptshop","agentos-runtime-long_chau"]`.
  - `guard.yaml` now fails the render when a rule names `agentos-runtime-` without `mcp.tool.target ==`.
  - The passthrough bearer reaches only AgentOS's own connector. Jira only ever gets the PAT.
- **Levels: ONE level function** `mcp_catalog_levels.derived_level(effects, *, declared=None, destructive=True)`. It is the only copy of the floors. `mcp_catalog_sync`, `mcp_policy.effective_level` (now a one-line delegate), `mcp_gate.mcp_step_levels` and `binding.check_mcp_tool_delegation` all call it.
  - **Reads**: the declared level, else L0.
  - **Writes**:
    - a DESTRUCTIVE write never goes below L3;
    - an undeclared write is L3;
    - a NON-destructive write keeps its declared level. Spec pass-2 puts the templated notify tools (`jira_add_comment`, `add_attachment`, `send_mail`, `send_employee_message`, `jira_create_issue`) at L2, so they run without approval.
  - **Corrupt stored level** → L5.
  - **Destructive flag**: `destructiveHint` must be explicitly `false` to count as non-destructive.
    - The policy reads it from `mcp_server_tools.annotations`, and `db_tool_lookup` returns `destructive`.
    - A row with no annotations (seeded rows, the pack `_pack_tool`) counts as destructive.
  - **Declaration source**: `Tool._meta["io.agentos/delegation-level"]`, else the seeded row's level. A write kept despite an upstream "read" ignores the declaration.
  - **Admin `set_tool_override`**: a level override can only RAISE. It may not go below `derived_level` of the label without an override:
    - the server's declaration when the label is unchanged;
    - otherwise the strict default.
    - Refusal code: `write_below_floor` (write) or `level_below_floor` (read).
- **Refusal audit** (`tool.call.failed`): adds `requester`, `acting_as` and `token_strategy`, computed by `acting_identity`:
  - owner-secret → the current owner of the run's workflow;
  - user → the requester;
  - client_credentials → `None`.
- **Metrics**:
  - `agentos_factory_runs_total{worker,workflow,trigger,outcome}` (chat and schedule: started/refused);
  - `agentos_factory_suggestions_total{workflow,decision}`.
  - Label hygiene: ids must match `^[a-z][a-z0-9_.-]{0,95}$`, else `other`. `wf_eph_*` → `ephemeral`. Enums outside the set → `other`. No person ids, credential ids or PATs.

## Tests (real output, PG :5434)
- `pytest services/tests/test_dwf_gate_*.py -n 0` → `38 passed, 1 warning in 9.80s`. After the ONE-level change, `test_dwf_gate_levels.py` alone → `19 passed in 4.09s`.
- After the ONE-level change, the regression (the 46 files plus every test file that imports `mcp_policy`/`mcp_gate`/`effective_level`, plus `process_ir_compile` and `edge_dispatch_device_step`) → `1446 passed, 8 skipped` (the `test_mcp_gate` red is gone now that C-run has settled).
- Regression (19 MCP suites, 6 `dwf_lib`, seed pack, activate, group-key, intent, teach, schedule-dispatch, lifecycle API, version-pin, owner-assign, error-contract and others, 46 files) → `1 failed, 1078 passed`.
  - The single failure is `test_mcp_gate.py::test_an_ad_hoc_write_plan_is_refused_not_run`. It is caused by the uncommitted C-run change `skill_types/__init__.py` `"action": {"tool_call","workflow_call"}` (the message says "has 2 possible operations"). It is not this slice.
  - An earlier run also had 2 seed-pack reds. They stayed red with my gate disabled, and are green now that the concurrent loader changes have settled.
- ruff: All checks passed. `secret-scan.sh` on changed files: `BLOCK=0 WARN=0 INFO=0 CLEAN`. `helm template` with values + values-local: rc 0.

## Red-on-revert (each reverted, run, then restored by hand)
| Revert | Result |
|---|---|
| `_load_default_hooks()` call | cold-process test **1 failed** |
| hub → `resolve_owner_identity` | identity **2 failed** |
| `dispatch` readiness call | chat refused **1 failed** |
| `schedule_identity` readiness call | schedule **1 failed** |
| `_errors` without `PublishRefused` | unarchive **1 failed** |
| `routes_teach` without `except` | activate **1 failed** |
| `derived_level` always legacy | levels **5 failed** |
| refusal audit without requester/acting_as | **1 failed** |
| guard rule off | guard **1 failed** |
| `_register()` removed | doors **6 failed** |
| policy: every write `max(tool, L3)` (old behaviour) | `test_a_declared_l2_notify_runs_without_approval` **1 failed** |
| policy ignores the row's `destructive` | `test_policy_reads_destructive_from_the_row_not_a_second_rule` **1 failed** |
| ONE function drops the destructive floor | `test_a_declared_l2_tool_marked_destructive_still_needs_approval` + the row test **2 failed** |
| ONE function: undeclared write → L0 | `test_an_undeclared_write_needs_approval_even_if_non_destructive` **1 failed** |
| admin floor check off | `test_an_admin_level_can_only_raise` + `test_write_tool_cannot_be_set_below_the_approval_floor` **2 failed** |

## Versions
- No new dependency (psycopg 3.3.6, prometheus_client 0.26.0, temporalio and helm already present).
- Context7 `/websites/agentgateway_dev`: `mcpAuthorization` CEL over `jwt.<claim>`, and `azp` as a Keycloak client-id claim, are documented.
- agentgateway forwarding of custom request headers to an MCP target: **unverified** (stage E2E on kind).

## Integration requests
1. **C-run `start_handoff_run`** (and the ticket path):
   - Before the `runs` INSERT, call `mcp_credential_gate.assert_run_ready(store, tenant_id=<target tenant>, workflow_id=<target id>)`.
   - Map `CredentialNotReady` → `ApplicationError(str(exc), type="CredentialNotReady", non_retryable=True)`.
   - Call `factory_metrics.record_run(worker=…, workflow=…, trigger="handoff"|"ticket", outcome="started"|"refused")`.
2. **C-run `workflow.py`, run end**: `record_run(worker, workflow, trigger=<run trigger>, outcome="succeeded"|"failed")`. `create_scheduled_run` should also SELECT `worker_id` so the schedule label is not `none`.
3. **`routes_workflows.py` publish**: change to `detail=f"Publish bị từ chối ({exc.reason}): {exc}"`. Today only the reason shows, so the sentence naming the skill and system is lost.
4. **`POST /runs`** (`routes_runs` / `_run_start_service`): after `assert_may_run`, call `assert_run_ready(store, tenant_id, workflow_id, definition=wf_data.definition_json)` and map it to 409. This is the manual run door.
5. **Suggest-mode decision site** (owner TBD): `record_suggestion(workflow=…, decision=…)`.
6. **Mock / SDK owner**: `tools/mcp_mock/contract.wire_tool` and `sdk ToolSpec.annotations` should emit `_meta["io.agentos/delegation-level"]` and `destructiveHint: false` for declared non-destructive writes. Until they do, a gateway refresh keeps those tools at L3. The seeded catalog row is honoured.
7. **Kind E2E**:
   - Worker env `AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>` and `AGENTOS_KEYCLOAK_INTERNAL_URL` must point at realm `agentos` (the code default is the v2 host).
   - Apply the gateway overlay with `--helm`.
   - Verify that the PAT and acting-as headers reach the jira-confluence mock through the gateway.

## Open questions
- **Resolved (orchestrator 2026-10-24, spec pass-2)**: policy and catalog use one level function, and a non-destructive declared L2 runs without approval.
- **B**: the existing admin *effects* relabel (write → read, "annotations are untrusted", pinned by `test_refresh_never_clobbers_an_admin_override`) still lowers a level. The raise-only rule applies to the level override. Should a write → read relabel be refused too?
- For L2 to take effect end to end, the server must mark these tools `destructiveHint: false` plus a declared level (IR-6). The current mock emits `destructiveHint: true` for every write. Seeded rows without annotations stay L3 until B-lib2's seed writer stores annotations.

## New debt
- P3: the hub-side refusal message labels the usage by `usage_id`/`skill_id`, not the skill's display name (resolver).
- P3: a seeded catalog level only ratchets up (once a refresh writes L3, L3 becomes the declared level).
- P3: the schedule metric label `worker=none` (see IR-2).
