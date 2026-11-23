# ams-approval-card-ticket-info — Stage 2 · T-6 done (#2310)

## Diff per file
| File | Change |
|---|---|
| `services/runtime/directory/approval_payload.py` | `approval_payload(..., step_id=None, step=None)`: the old body is now `_with_manager` (unchanged, still fail-soft, caller-supplied `manager` wins); `approval_payload` awaits it, then `approval_ticket.enrich_card(store, run_id, base, step=step, step_id=step_id)` (never raises). Function was already `async`; only caller is the activity. |
| `services/runtime/workflow.py` | +1/−1: `approval_payload(store, run_id, payload, summary=summary, step_id=step_id)` in activity `record_governed_approval_step`. Workflow body untouched. |
| `services/runtime/approval_card_enrich.py` (NEW, 33 LOC) | `enrich_card_for(executor, wf, step, ctx, payload)`: `enrich_card(executor.store, ctx.run_id, payload, step=step.model_dump(exclude_none=True), step_id=step.id, definition=wf.model_dump(exclude_none=True))`; objects without `model_dump` (plain test doubles) pass `None`. Own module because `executor_governance`/`approval_amendments` are at the 500 LOC budget. |
| `services/runtime/executor_governance.py` | `handle_approval`: after the narrative block, before `evaluate_and_maybe_auto_approve`, `payload = await enrich_card_for(...)` (+3 lines). |
| `services/runtime/approval_amendments.py` | `settle_in_process`: re-opened card payload goes through `enrich_card_for` (keeps title/ticket_view with `PROBLEM_KEY`). Net 0 vs before after tightening (500 LOC). |
| `services/api/_approval_filters.py` | local `_ISSUE_KEY` + `import re` removed; `from services.runtime.approval_ticket import ISSUE_KEY_RE` (api→runtime import direction already used in `services/api`). Pattern identical. |

## Where store / run_id / step come from
- Temporal: activity has `store = Store()`, `run_id`, `step_id`; `enrich_card` resolves step/definition itself from `step_id` (`definition_for_activity`). Reopen path `_settle_amendments` calls the same activity ⇒ covered (no separate edit).
- In-process: `executor.store`, `ctx.run_id`, `step` (WorkflowStep dump), `wf` (WorkflowDefinition dump, gives `domain`).

## LOC
workflow.py 2218 (baseline ceiling 2218, `git diff --stat`: 1 insertion, 1 deletion) · approval_amendments.py 500 · executor_governance.py 487.

## Tests
- NEW `services/tests/test_approval_ticket_engines.py` (6, pure): activity passes `step_id`; `approval_payload` enriches; `enrich_card_for` args + non-dumpable double; `handle_approval` mints with enriched payload; re-opened in-process card enriched (with problem).
- `test_approval_payload_manager.py` +1 (ticket card next to manager, step_id forwarded). 
- `test_notification_feed.py` +1 R-7 (`test_the_card_title_never_reaches_the_notification_item`, pure on `approval_items`, but the module imports `services.api.app` ⇒ needs the DB env; NOT run here).
- Run locally with `--noconftest -o addopts="" --timeout 60` and `AGENTOS_DB_URL` dummy: engines + payload_manager = 14 passed. Not run (need PG/EKS): `test_notification_feed.py`, `test_approval_filters.py`, `test_governance_policy_enforcement.py`, `test_mre_risk_gating.py`, `test_pre_action_audit_gate.py` (they call real `handle_approval`; `enrich_card` is fail-soft so they should be unaffected — run on EKS).
- ruff clean on all changed files; `import services.runtime.workflow, executor_governance, approval_amendments, directory.approval_payload, services.api._approval_filters` OK (with dummy `AGENTOS_DB_URL` set for the api import).
- Not committed.
