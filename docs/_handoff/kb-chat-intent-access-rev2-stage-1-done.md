# kb-chat-intent-access Rev 2 — Stage 1 done

## Agent A — T-9 (part) + T-10 (R-7 visibility, R-9 helpers)

### Files changed
- NEW `services/runtime/workers/membership_access.py` (140 LOC)
- `services/api/routes_workflows.py` (443 → 441 LOC; net −2)
- NEW `services/tests/test_workflow_visibility_rev2.py` (302 LOC; 13 pure + 83 PG cases)

### Public API — `services.runtime.workers.membership_access`
All SQL uses named params bound by `membership.assignment_params` (`wm_sub`, `wm_units`, `wm_roles`, `wm_bypass`). `target` = a `Store` or a psycopg conn (`membership.cursor_of`).
- `RUNNER_MEMBER_ROLES = ("owner", "user")`: `worker_members.role` values that grant run (AD-8: not `approver`).
- `owner_predicate(alias="w") -> str`: `(%(wm_sub)s <> '' AND (a.owner_sub = %(wm_sub)s OR (coalesce(a.owner_sub,'') = '' AND a.created_by = %(wm_sub)s)))`. Same rule as `context._WORKFLOW_SQL_TEMPLATE`, plus one guard: an empty sub owns nothing. **context.py binds `%(sub)s`, not `%(wm_sub)s`**. When Stage 2 swaps in `owner_predicate`, it must bind `wm_sub` (it already merges `assignment_params`, so drop the duplicate owner clause and keep `sub` only for `_SKILL_SQL`).
- `explicit_member_predicate(alias="w") -> str`: OR of the `user_member` / `unit_member` / `role_member` atoms from `membership._fragments`, limited to `m.role IN ('owner','user')`. The role filter is added to the worker-id expression, so the atoms are the same strings `assignment_predicate` uses. A NULL worker matches nothing. Bind `assignment_params`.
- `visible_workflow_ids(target, principal, *, tenant_id: str) -> list[str] | None`: `None` for admin (no filter). Otherwise it runs one statement, `SELECT w.id FROM workflows w WHERE w.tenant_id=%(wm_tenant)s AND (owner_predicate OR assignment_predicate) ORDER BY w.id`.
- `workflow_visible(target, principal, workflow_id, *, tenant_id: str) -> bool` (**new helper, not in spec list**): the single-row twin, built from the same SQL plus `AND w.id=%(wm_wf)s`. Admin ⇒ True. It is used by the detail doors so they do not fetch the whole id set.
- `may_trigger(target, principal, workflow_row) -> membership.Decision`. `workflow_row` needs `worker_id`, `tenant_id`, and optionally `ephemeral`.
  - With `has_permission(runs.trigger)`, it returns `membership._assignment_decision(...)`, i.e. exactly the old `may_run` result. It deliberately does NOT call `may_run`.
  - Without it, it denies `no_permission` when there is no worker or the plan is `ephemeral`. Otherwise it probes the runner rows → `Decision(True, "explicit_user"|"explicit_org_unit"|"explicit_role")`, else `no_permission`. `legacy_no_roster` without the permission ⇒ deny.

### How routes call it
- `list_workflows`, non-admin: after `tenant_id = ?`, it calls `vis = visible_workflow_ids(store, p, tenant_id=tenant_of(p))` and, if not None, appends `id = ANY(?)` + `vis` to the existing `where`/`params`. `paginate_query` is unchanged, and `total` is filtered too.
- `_load_owned_workflow(..., principal=None)` / `_assert_owned(..., principal=None)` take a new optional kwarg. With a principal and not `is_admin`, a row that is not visible ⇒ None ⇒ the same `WORKFLOW_NOT_FOUND` 404 (AD-7). Without a principal they behave as before (tenant only).
- `get_workflow` passes `principal=p` ⇒ `/workflows/{id}` and `/v2/workflows/{id}` (+ v2 input-options and run, which call `get_workflow`) hide the row. v2 list inherits through `list_workflows`.

### Stage 2 must know
1. **Doors not yet passing `principal`** (files I may not edit): `routes_workflows_schedule.py` lines 185/269/279/370/563 (`_assert_owned` wrapper at line 46 has no `principal` kwarg), `_workflows_publish.py:53/55`, `_workflows_lifecycle_routes.py:351`, `_workflow_lifecycle.py:50`. R-7's "every door through `_load_owned_workflow`/`_assert_owned`" is satisfied only once these pass `principal=p` (at minimum, schedule GET line 279, because `v2_get_workflow` calls `get_schedule`; get_workflow already 404s first there). None of these files is in Stage 2's list. The orchestrator must assign them or record a deviation.
2. **Recursion**: if `membership.may_run` delegates to `may_trigger`, keep the `has_permission` check out of the path (`may_trigger` → `_assignment_decision`, never `may_run`). Suggested: `def may_run(target, p, row): from .membership_access import may_trigger; return may_trigger(target, p, row)` (lazy import: `membership_access` imports `membership`).
3. **Existing test to update**: `test_tb_perm_membership.py::test_without_runs_trigger_nothing_runs_even_when_assigned` (a user row with role `user`, no `runs.trigger`, expects `no_permission`). Under R-9 that is now ALLOWED (`explicit_user`). Rewrite it to use the `approver` role (still denied) or no roster.
4. `context.allowed_labels` / `admits`: the R-9 SQL shape is `(<runs.trigger> AND assignment_predicate) OR explicit_member_predicate` (with `NOT ephemeral` already in the query). The pure atoms come from the same `_fragments`. `test_pg_explicit_member_predicate_agrees_with_may_trigger_without_permission` pins set ↔ row for the explicit half.
5. Approver-only members SEE the workflow (assignment_predicate counts every roster role) but cannot run it (AD-8).

### Tests
- Pure (`--noconftest -k "not pg"`): `test_pure_owner_predicate_…`, `test_pure_explicit_member_predicate_counts_only_runner_rows`, `test_pure_runner_roles_are_a_strict_subset_…`, `test_pure_visible_sql_is_one_named_param_statement_…`, `test_pure_admin_needs_no_filter_and_touches_no_db`, `test_pure_with_runs_trigger_the_old_assignment_decision_decides`, `test_pure_without_runs_trigger_no_worker_or_ephemeral_is_denied[3]`, `test_pure_without_runs_trigger_an_explicit_runner_row_decides[4]` → **13 passed**.
- PG (not run here; G13): `test_pg_visible_set_and_single_row_agree_with_the_table[25]`, `test_pg_may_trigger_matches_the_table[25]`, `test_pg_explicit_member_predicate_agrees_…`, `test_pg_list_route_filters_and_total_counts_only_visible[4]`, `test_pg_admin_list_is_unchanged_and_cross_tenant`, `test_pg_get_route_404_when_hidden[25]`, `test_pg_assert_owned_without_principal_keeps_tenant_only_behaviour`, `test_pg_v2_list_inherits_the_filter`. They call the route handlers directly with `_get_store` patched to `pg_store`. The truth table is `VISIBLE`/`TRIGGERS` in the file.

### Exit gate output
```
ruff check (3 files): All checks passed!
pytest --noconftest -k "not pg": 13 passed, 83 deselected in 0.43s
pytest --collect-only: 96 tests collected
wc -l: 140 membership_access.py · 441 routes_workflows.py · 302 test_workflow_visibility_rev2.py
lint-guardrails.sh --staged (3 files staged temporarily, then unstaged): File Size PASS … ALL CLEAN
```

## Agent C — T-12 + T-13 (R-11 tool access as data)

### Files changed
- `services/runtime/tools/mcp_schema_ddl.py` (402 → 411): one statement appended to `statements()` after the `credential_system` block: `ALTER TABLE mcp_servers ADD COLUMN IF NOT EXISTS allowed_roles TEXT[]` (NULL default, no CHECK; the vocabulary is validated at the admin door). Applied by `migrations/mcp_hub.py` (imports `statements`), so it is idempotent on a second pass.
- NEW `services/runtime/tools/mcp_access.py` (110 LOC): THE rule + loader + writer.
- `services/runtime/ai/mcp_tool_choice.py` (284 → 305): `McpToolView.allowed_roles: tuple[str, ...] | None = None` (last field, default, so positional construction is unchanged); `tenant_mcp_tools` fills it from `mcp_access.server_roles(conn, tenant_id)` (`conn=None` ⇒ `{}` ⇒ open); `check_tool_choice(name, allowed, *, side=None, principal=None)` raises the new `ERR_TOOL_ROLE = "ERR_MCP_TOOL_ROLE"` (`ToolChoiceError`, same prefix shape as `ERR_MCP_TOOL_NOT_ALLOWED` / `ERR_MCP_TOOL_SIDE`) when `principal` is given and `principal_may_use` is False.
- `services/runtime/ai/mcp_chat_plan.py` (+2 net): `compile_tool_plan` calls `check_tool_choice(ref, allowed, principal=principal)`. That is the only caller I changed. `surface_cowork.park_confirmation` already catches `ToolChoiceError` and returns the held `policy_denied` card. Its text, "Công cụ này chưa được mở cho đơn vị", does not name roles; I left it unchanged because the file is not mine.
- `services/api/routes_mcp_servers.py` (273 → 317, budget 400): PATCH body + view; see below.
- NEW `services/tests/test_mcp_allowed_roles.py` (~250 LOC).

### `mcp_access` public API (exact signatures)
- `tool_allowed(principal_roles: Iterable[str] | None, is_admin: bool, allowed_roles: Iterable[str] | None) -> bool`: NULL or empty ⇒ True; admin ⇒ True; otherwise the role sets must intersect.
- `principal_may_use(principal: Any, allowed_roles: Iterable[str] | None) -> bool`: reads `principal.roles` and `principal.is_admin` (a missing attribute counts as no roles and not admin).
- `validate_roles(roles: Iterable[str] | None) -> list[str] | None`: strip, dedupe, sort. `None` / `[]` ⇒ `None`. A role not in `services.api.auth.VALID_ROLES` (lazy import, as in `membership_store.validate_member`) or more than `MAX_ROLES=32` roles ⇒ `RoleValidationError(ValueError)`, `.code = "invalid_role"`.
- `server_roles(conn: Any, tenant_id: str) -> dict[str, tuple[str, ...] | None]`: one `SELECT server_key, allowed_roles FROM mcp_servers WHERE tenant_id = %s`. `conn is None` or an empty tenant ⇒ `{}`.
- `set_allowed_roles(conn, *, tenant_id: str, server_key: str, roles: list[str] | None, actor: str) -> bool`: an UPDATE that does **not commit**. False ⇒ no such server.

### API shape (`PATCH /admin/mcp/servers/{server_key}`, `GET /admin/mcp/servers`, `POST` too)
- Body `ServerUpdateBody.allowed_roles: list[str] | None` (max 32). **Absent ⇒ unchanged** (detected via `model_fields_set`). **Explicit `null` or `[]` ⇒ cleared to NULL (open).** A list is validated and normalised (sorted, deduped).
- A role outside `VALID_ROLES` ⇒ 422 `VALIDATION_ERROR` via the module's `_catalog_problem` (`field="invalid_role"`), and nothing is written. Unknown server ⇒ 422 `unknown_server`, as before. A body with only `allowed_roles` is a valid change, so it does not raise `nothing_to_change`.
- One transaction: the roles UPDATE goes first, uncommitted, then `update_server` commits both or rolls both back. Roles only ⇒ committed in the route helper `_update`. The audit `admin.mcp.server_update` payload `changes` includes `allowed_roles`.
- View: every server dict (GET list, PATCH response, POST response = `None`) carries `allowed_roles: list[str] | null`. It is merged in the route (`_with_roles`) because `mcp_catalog_views.list_servers` is not in my file list. **Cleaner follow-up:** add `"allowed_roles": s.get("allowed_roles")` to `list_servers` and drop `_with_roles`.

### ⚠ Contract follow-up the orchestrator MUST apply (files outside my list)
`test_routes_mcp_servers.py::test_responses_match_the_openapi_contract_field_by_field` and `::test_server_responses_match_the_openapi_contract` compare views/body to `contracts/openapi/agentos-core.yaml` key-for-key. They go **red** until the contract has the field. A ready patch, checked with `git apply --check`:
`/tmp/claude-1001/-home-hungnt49-agentos/a03d130f-003a-4fa9-b563-af40c6cd029e/scratchpad/contract-allowed-roles.patch`
It adds `allowed_roles: [array,'null'] of string` to `McpServer` properties and to `McpServerUpdateRequest` (maxItems 32), and changes the test line `set(EDITABLE) | {"tenant_id", "reason"}` → `| {"tenant_id", "reason", "allowed_roles"}`. Then run `make contracts-gen` (I did not run it: toolchain under `scripts/contracts/` not installed in the worktree) and `make contracts-check`.

### Stage 2 — how `intent/context.py::_tool_labels` should call it (R-11 + R-12)
- The tenant tool source is **`services.runtime.ai.mcp_tool_choice.tenant_mcp_tools(conn, tenant_id)`**: the same function `compile_tool_plan` uses (`catalog` defaults to `binding.tool_catalog()`, policy = `mcp_policy.resolve_tool_policy`, i.e. `mcp_server_tools` enabled ∩ `mcp_servers.allow_tools`). Its keys are the registry names `mcp:<server>.<tool>`, which are exactly the `ToolRegistry.list_tools()` names `_tool_labels` iterates (`mcp_catalog_sync.registry_descriptors`).
- Suggested shape: `_tool_labels(conn, principal, tenant_id)` keeps every non-`mcp:` registry tool as today. For an `mcp:` name it keeps the label only when `name in views` **and** `mcp_access.principal_may_use(principal, views[name].allowed_roles)`, with `views = tenant_mcp_tools(conn, tenant_id)` computed once per call. Use the same predicate the run door uses, never a copy.
- `tenant_mcp_tools` raises `McpPolicyDenied` only per tool, and those tools are skipped. A DB error on `server_roles` propagates. Decide in Stage 2 whether the suggestion path degrades (drop all `mcp:` labels, fail-closed) or raises.
- Not wired (out of my list, note for review): `ai/_mcp_compose.py` (Dạy việc) calls `check_tool_choice` with no `principal`, so it only gets the tenant-level check. That is intended: no runner is known at composition time. Run-time `mcp_call` does not re-check roles. Chat enforcement is the compile step.

### Tests (`services/tests/test_mcp_allowed_roles.py`)
- Pure: `test_tool_allowed_rule[6]`, `test_principal_may_use_reads_roles_and_admin_and_fails_closed_without_them`, `test_validate_roles_normalises_and_refuses_unknown_roles`, `test_check_tool_choice_refuses_a_person_without_the_servers_role`, `test_compile_tool_plan_refuses_the_hr_tool_for_a_member`, `test_tenant_views_carry_the_server_allowed_roles`.
- PG (not run here, G13): `test_pg_migration_adds_allowed_roles_and_runs_twice`, `test_pg_tenant_tools_carry_roles_and_the_rule_refuses`, `test_pg_patch_allowed_roles_round_trips_and_null_clears`, `test_pg_patch_unknown_role_or_server_is_422_and_writes_nothing` (the last two need the contract patch only for the sibling contract tests, not for themselves).

### Exit gate output
```
ruff check routes_mcp_servers.py mcp_tool_choice.py mcp_access.py mcp_schema_ddl.py mcp_chat_plan.py: All checks passed!
pytest --noconftest test_mcp_allowed_roles.py -k "not pg": 11 passed, 4 deselected
Existing suites, per file, --noconftest, before (worktree at HEAD) vs after: IDENTICAL
  test_mcp_chat_tool 18p/3E · test_mcp_chat_self_request 12p · test_mcp_teach_proposal 10p/1E ·
  test_mcp_initiator_bind 4p · test_teach_rec_compose 9p · test_teach_rec_pa_compose 12p ·
  test_device_action_step 21p/4E · test_dwf_s1b_gen 9p   (E = PG fixture missing, same on HEAD)
  (test_routes_mcp_servers / test_mcp_admin_tool_examples import services.api.app ⇒ need AGENTOS_DB_URL; PG run)
wc -l: 317 routes_mcp_servers.py (≤400) · 305 mcp_tool_choice.py · 110 mcp_access.py · 411 mcp_schema_ddl.py · 323 mcp_chat_plan.py
lint-guardrails.sh --staged (temp index, my 6 files): ALL CLEAN
```
