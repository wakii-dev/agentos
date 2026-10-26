# digital-worker-factory — Stage S1c-fix (F-1 approval parity · F-2 one empty-cell rule · D-1 replay gates) — 2026-10-25

> Worktree `tmp/wt-factory-s1` (branch `feat/digital-worker-factory-s1`). Nothing committed. No kind.
> Harness: **Governance** (F-1, one approval decision for both engines) · **Validation** (F-2, rule-table checks judged by the one empty-cell rule, predicate refused fail-loud) · **Orchestration** (D-1, `workflow.patched` replay safety).

## Files
| File | Change |
|---|---|
| `services/runtime/approval_decision.py` | NEW pure `approval_branch(decision, has_on_approve)` → `dispatch_on_approve` / `proceed` / `reject` |
| `services/runtime/executor_governance.py` | `handle_approval` asks it; approved without `on_approve` now returns `{approval_id, status: approved, decided_by}` (it used to run `on_reject` and raise `_ApprovalRejected`) |
| `services/runtime/workflow.py` | governed approval path asks the same function (same commands, no patch needed); `for_each` dispatch gated `workflow.patched("step-for-each-v1")`; once per run `workflow.patched("ref-list-index-v1")`, an un-patched run sets `vars_["_ref_no_list_index"]=True` (2068 ≤ 2218 ceiling) |
| `services/runtime/refs.py` | `LIST_INDEX_PATCH`, `NO_LIST_INDEX_KEY`, `lists_indexable(vars_)`; `walk_path(..., index_lists=True)` |
| `services/runtime/workflow_resolve.py`, `specs/guard.py` | `_lookup` passes `index_lists=lists_indexable(vars_)` |
| `services/runtime/step_for_each.py` | `FOR_EACH_PATCH = "step-for-each-v1"` |
| `services/runtime/operations/_detect_partition.py`, `detect.py` | `check_form="conditions"`: a predicate check is refused (OperationError); unknown form refused |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | `params_detect.check_form` enum `["conditions"]` + if/then: checks require `conditions` |
| `packs/library-rules.json` → 1.2.0 | NEW `rule_check_summary@1.1.0` (op pins `check_form: conditions`); 1.0.0 kept (immutable, pins) |
| `packs/trials/library-rules.json` | contract case for 1.1.0 (''/null/absent key ⇒ same empty cell; predicate refused) |
| `services/tests/test_s1c_data_support.py` | shim removed: W1-01 s03 facts `${s02_detect.extraction.data.<f>?}` (null stays null); s03 pinned `rule_check_summary@1.1.0` with checks as `conditions[]` (`W1_CHECK_CONDITIONS`, reasons/severity from the pack) |
| `services/tests/test_s1c_data_for_each.py` (1 line, not owned) | dispatcher unit test simulates a patched run (`workflow.patched` → True) — it calls `_execute_step` outside a workflow |
| tests `test_s1c_fix_{approval,rule_table,replay}.py` + fixtures `run_workflow_index_foreach_{prepatch,patched}_history.json` | 18 tests |

## Contracts / shapes
- `approval_branch`: only `decision.status == "approved"` passes; non-dict/missing ⇒ `reject`. Dev engine step output on proceed: `{approval_id, status:"approved", decided_by}`; Temporal unchanged (`{status}`).
- detect op param `check_form: "conditions"` (optional; absent = predicates allowed — intake lane unchanged). Bind: schema error at `operations/0/params`; run: `OperationError("checks [...] use a predicate — this rule table takes conditions[] only")`.
- Empty cell under conditions: `''`, blank, `None`, NaN (key absent in a row) ⇒ empty. A column NO row has ⇒ still fail-loud (typo guard, same as filters).
- Temporal: patch ids `ref-list-index-v1` (eager, once per run), `step-for-each-v1` (at a for_each step). Gate travels in the blackboard because `specs.guard` is passed through the sandbox and `workflow_resolve` is not (two `refs` module instances — a ContextVar/module flag does not reach both; tried, failed, replaced).

## Exit gate (real output)
- `test_s1c_fix_*` + `test_s1c_data_*` → `test_s1c_fix_approval 7 passed`, `rule_table 6 passed`, `replay 4 passed, 1 skipped (recorder)`, `test_s1c_data_pilot + rule_table 23 passed`, `test_s1c_data_for_each 21 passed`.
- Regression 93 files (executor/dsl/workflow/replay/approval/governance/risk/DAG/s1/s1c/dwf library/detect/conditions/guard/for_each/frontier/parity), 4 chunks: `311 passed` · `505 passed, 1 skipped` · `3 failed, 288 passed` · `3 failed, 251 passed`. The 6 reds are the ones S1c-data already listed: pre-existing `test_sot_guard::test_no_raw_os_environ_outside_config_home`, `test_workflow_update_owner_gate` ×2; intended (pilot bindings not yet in the packs) `test_s1_w1_pack::…declared_platform_gaps`, `test_s1_w3_pack::test_lint_reports_no_finding` (`data_flow` findings). (The for_each dispatcher red found in chunk 3 is fixed above.)
- ruff clean; `secret-scan.sh` on new/changed files `BLOCK=0 WARN=0 INFO=0 CLEAN`.

## Pre-existing proof (F-1)
Detached worktree at clean `origin/ci` 7093f7d0 (removed): the approval tests → `2 failed, 2 passed` (approved plain approval stops the run, linear + DAG).

## Red-on-revert (reverted, ran, restored)
- F-1 executor `proceed` branch off → `3 failed` (linear, dag, **W1-02 Jira writes after approval**).
- F-2 check_form enforcement off (schema if/then + engine) → `3 failed`; W1 s03 back on 1.0.0 predicates with null facts → pilot W1-01 fails with the original crash `TypeError: 'in <string>' requires string as left operand, not NoneType`.
- D-1 index gate off → pre-change history replay `NondeterminismError`; for_each gate off → `NondeterminismError` (both fixtures).

## Integration requests
1. W1 pack `s03_evaluator` (wf_ams_w1_01): pin `rule_check_summary@1.1.0`, checks as `conditions[]` — exact data `W1_CHECK_CONDITIONS` / `_w1_checks` in `test_s1c_data_support.py`; facts bound `${s02_detect.extraction.data.<f>?}`.
2. Generator: emit rule checks as `conditions[]` and pin the newest rule definition.

## Findings / new debt
- **D-4 (P2)** `rule_table_decision@1.0.0` (W3 uses 8 predicate checks) still accepts predicates; a `1.1.0` with `check_form` breaks the T-0c "18 definitions current = 1.0.0" pins in `test_dwf_library_defs.py` — do it with the W3 migration.
- **D-5 (P3)** `rule_check_summary@1.0.0` stays installable (immutability) with predicate checks; deprecate via `skills.lifecycle` once no pin uses it.
- **D-6 (P3)** Temporal legacy (pre-`governance-policy-quorum-v1`) approval branch still treats approved-without-`on_approve` as reject — kept verbatim for replay; `deprecate_patch` it when no pre-quorum run can be in flight.
- **D-7 (P3)** two `services.runtime.refs` instances inside the Temporal sandbox (passthrough guard vs sandboxed body) — any future module-level state there will diverge; documented in `refs.NO_LIST_INDEX_KEY`.

## Versions
temporalio **1.30.0** installed; Context7 `/temporalio/sdk-python` (latest listed 1.34.0): `workflow.patched(id)` current, not deprecated; `deprecate_patch` is the later removal step. No new dependency.
