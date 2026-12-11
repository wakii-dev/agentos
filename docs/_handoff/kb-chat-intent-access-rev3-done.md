# kb-chat-intent-access Rev 3 — done (GitLab #3038)

> Spec: `docs/specs/kb-chat-intent-access.html` (Changelog 2026-12-11 Rev 3; AD-11..AD-14; T-18..T-23).
> B 2026-12-11: OQ-6 and OQ-7 decided "follow the proposals". Branch `feat/3038-kb-chat-intent-access`
> (from `origin/ci`). Not committed, not pushed.

## Behaviour

| Item | Before | After |
|---|---|---|
| OQ-7 `can_rerun` (`GET /v2/runs/{id}`) | `runs.trigger` checked on its own, then the run rule | only the run rule: `resolve_workflow_for_run(principal=…)` → `assert_may_run` → `membership_access.may_trigger`. An explicit roster member (R-9) without `runs.trigger` gets `can_rerun: true`. |
| OQ-7 `GET /v2/runs/{id}/inputs` | `require_permission("runs.trigger")` on the route | `current_principal`; `require_run_access` + the same run rule. A refusal keeps the `assert_may_run` 403 shape (`reason`, `worker_id`, `permission` when `no_permission`). |
| Tool role at confirm | checked only when the card was parked (`compile_tool_plan`) | checked again in `routes_chat_gateway._prepare_confirm`, after the run rule and before the confirmation is consumed (`_chat_dispatch.assert_tool_still_allowed` → `mcp_chat_plan.recheck_tool_plan` → `check_tool_choice(principal=…)` → `mcp_access.principal_may_use`). Refusal is 403 `PERMISSION_DENIED`, `reason: tool_not_allowed`, `tool_error: ERR_MCP_TOOL_ROLE` (or `ERR_MCP_TOOL_NOT_ALLOWED`). The confirmation is not consumed. Portal `/kb/chat/confirm` + `/kb/chat/recheck` answer with a held card that uses the refusal's own text (`_held_hint`), not the run-role hint. |
| Held card on a role refusal (`surface_cowork.park_confirmation`) | "Công cụ này chưa được mở cho đơn vị — em chưa làm được." | `mcp_chat_plan.tool_refusal_text`: for `ERR_MCP_TOOL_ROLE`, "Công cụ này chỉ mở cho người giữ vai «hr.operator», …. Anh chị nhờ quản trị hệ thống gán vai rồi hỏi lại giúp em nhé." Other reasons keep the old text. The roles come from `ToolChoiceError.roles` (new keyword-only attribute, default `()`). |
| OQ-6 read doors | tenant filter only | `_workflows_lifecycle_state._load(…, principal=…)` (+ `version_rows` / `version_row`) also calls `membership_access.workflow_visible`. A hidden workflow raises `WorkflowNotFound` and the door returns 404, like `GET /workflows/{id}` (AD-7). Doors that now pass `principal=p`: `GET /workflows/{id}/versions`, `…/versions/diff`, `…/versions/{ref}`, `GET /workflows/{id}/stored-templates`, `…/stored-templates/{input}/versions/{v}/download-url`, `GET /workflows/{id}/param-sets/{step}`, `GET /issues/regressions`. `GET /v2/workflows/{id}/input-options` already called `get_workflow` (R-7). It only gets a test. |

## Files (code)

| File | Lines now | Change |
|---|---|---|
| `services/api/_run_rerun_service.py` | 249 | `can_rerun` no longer calls `authorize(runs.trigger)` |
| `services/api/routes_v2_runs_inputs.py` | 48 | dependency `current_principal` |
| `services/api/_chat_dispatch.py` | 396 | `TOOL_REFUSED_REASON`, `assert_tool_still_allowed` |
| `services/api/routes_chat_gateway.py` | 400 (budget 400) | one call in `_prepare_confirm`; import split; one comment shortened by a line to stay at budget |
| `services/api/routes_kb_chat_intent.py` | 259 | `_run_refused` → `_held_hint` (run rule → `run_role_hint()`, tool refusal → its detail) |
| `services/runtime/ai/mcp_chat_plan.py` | 349 | `recheck_tool_plan`, `tool_refusal_text` |
| `services/runtime/ai/mcp_tool_choice.py` | — | `ToolChoiceError(..., roles=…)`; the role refusal carries `view.allowed_roles` |
| `services/runtime/ai/surface_cowork.py` | 499 (budget 500) | held card text from `tool_refusal_text` |
| `services/api/_workflows_lifecycle_state.py` | 453 | `principal=` on `_load`, `version_rows`, `version_row`; imports `workflow_visible` |
| `services/api/_workflows_lifecycle_routes.py` | 446 | read doors pass `principal=p` |
| `services/api/routes_workflow_templates.py`, `routes_workflow_param_sets.py`, `routes_issues.py` | — | read branch passes `principal=p` |
| `docs/specs/kb-chat-intent-access.html` | — | Changelog, AD-11..AD-14, T-18..T-23 (⬜), OQ-6/OQ-7 decided |

## Tests (beside existing ones, same style)

- `services/tests/test_access_rev2_doors.py` (777 lines): 5 pure (`test_pure_cowork_confirm_rejudges_the_tool_role_before_consuming`, `test_pure_kb_confirm_tool_refusal_is_a_held_card_with_its_own_reason`, `test_pure_v2_run_inputs_door_has_no_runs_trigger_gate`, `test_pure_can_rerun_is_the_run_rule[True|False]`) + 5 PG (`test_pg_rerun_doors_follow_the_run_rule[<SCENARIOS>]`).
- `services/tests/test_mcp_allowed_roles.py` (324): 4 pure (`recheck` ×2, confirm 403, held-card text).
- `services/tests/test_workflow_visibility_doors.py` (385): 9 pure (7 read doors 404 when hidden, v2 input-options, `_load` keeps admin and callers without a principal) + 4 PG (version history 404 for a non-member, normal for member/owner/admin).

## What was run

- Local throwaway venv (scratchpad, `uv`, `services/requirements.txt` minus torch/spacy/presidio), `--noconftest -o addopts=''`:
  - the three test files, non-PG: **70 passed** on the branch.
  - the same three test files copied onto a `git archive` of the merge-base with `origin/ci`: every new test **fails or errors** (red before), except `test_pure_v2_input_options_404_when_hidden`, which only pins behaviour that already existed.
  - 46 test files that import a changed module, non-PG (`-k "not pg"`, dummy DB URL): **inconclusive**. Without PostgreSQL, 4 modules fail at import (`psycopg.OperationalError`) and other tests hang on DB connects until the 20 s timeout. The pipeline must cover this.
- `ruff check` (via `uvx`) on all changed `.py`: clean. `py_compile`: clean.

## Not run

- Any PostgreSQL-backed test (`test_pg_*`, `test_run_rerun.py`, etc.). Per instructions this was not done locally and no EKS job was started. The CI pipeline must run them (T-22).
- Deploy + E2E (T-23).
- No commit, push, or stash.

## Doors left out (with reason)

- `POST /workflows/{id}/versions/{ref}/restore`, template upload, `PUT param-sets`: write doors behind `load_for_write`. Only the owner or an admin passes, and the owner always sees the workflow.
- `routes_notify_recipients` GET/PUT: requires `can_write` (owner/admin), so it is already narrower than R-7.
- `_teach_activation_extras._load(...)`: internal caller with no principal, unchanged.
- Admin: unchanged (no filter).

## Review Pass 3 (2026-12-11)

- No P0/P1/P2. Added 2 pure tests: `test_access_rev2_doors.py::test_pure_cowork_confirm_replay_is_rejudged_too` (file now 794 lines, budget 800) and `test_mcp_allowed_roles.py::test_confirm_refuses_a_tool_withdrawn_from_the_tenant_after_parking` (341).
- The three test files, non-PG: **72 passed**. `ruff check` on all changed `.py`: clean.
- Still not run: PostgreSQL tests (T-22), deploy + E2E (T-23).
