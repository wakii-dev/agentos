# UC10-Succeed — Stage 1 (R1) DONE

> Branch `harden/uc10-succeed` off `harden/runtime-reliability` (preserves prereq `0402164`). MR → `ci`.
> SDD: `docs/design/uc10-succeed-hardening.html` (Stage 1 section written).

## Root cause (live-verified 2026-06-19)
20 stuck `Running` `RunWorkflow` executions from **2026-06-11** (8 days), all from the deprecated
`sched_finance.tax_reconciliation.v1` schedule. Live history analysis:
- arity histogram `{3: 20}` → all started with the CORRECT 3-arg shape (NOT the single-dict arity bug).
- last-event `{9: 14, 8: 6}` → wedged on `WorkflowTaskFailed`/`WorkflowTaskTimedOut`.
- 15 carry `RestrictedWorkflowAccessError: Cannot access platform.python_implementation … from inside a workflow`
  (jsonschema→attrs import-time `platform.python_implementation()` inside the Temporal sandbox).
- A workflow-TASK failure has no max-attempts → retried FOREVER → churns the worker.

The going-forward fix for the sandbox-poison class is ALREADY in code: `services/runtime/specs/__init__.py`
PEP-562 lazy `__getattr__` (commit `9742456`) — so NEW runs do not re-poison. The 20 were pre-fix residue.

## Deliverables (all done)
- **D1 purge** `scripts/ops/purge_legacy_orphan_runs.py` (289 LOC). Predicate (conservative — never touches a
  healthy run): last event ∈ {WorkflowTaskFailed(9), WorkflowTaskTimedOut(8)} AND age ≥ `--min-age-days`(=1)
  AND (terminal-poison-msg OR timed-out). `--dry-run` default; `--apply` terminates + deletes matching `sched_<id>`.
  Connects via config SoT (`get_temporal_host`/`get_temporal_namespace`). **Run IN-POD** (laptop can't resolve
  cluster DNS): `kubectl cp` to a worker pod `/tmp`, then `kubectl exec … -- env PYTHONPATH=/app python /tmp/purge_legacy_orphan_runs.py --dry-run|--apply`.
- **D2 arity shim** `services/runtime/workflow.py`: `_ARITY_SENTINEL` + pure `_is_legacy_arity(run_id, wf_def_id, inputs)`
  + `RunWorkflow.run(self, run_id, workflow_def_id=_ARITY_SENTINEL, inputs=_ARITY_SENTINEL)` raising
  `ApplicationError(type="LegacyScheduleArity", non_retryable=True)` as the FIRST statement. Determinism-safe:
  valid 3-arg call issues no new command → byte-identical replay → no `workflow.patched` gate needed.
- **D3 reaper**: existing `_reap_orphan_schedule`(562) + `create_scheduled_run`(597) self-heal already covers
  "schedule maps to dead workflow" (reap + non-retryable WorkflowNotFound, commit `4cdee32`). Added a PG-free
  regression pin instead of redundant code.
- **D4 test** `services/tests/test_uc10_arity_shim.py` (216 LOC): **8 passed in 5.90s**.

## Verification evidence
- `8 passed` — PURE `_is_legacy_arity` truth table + REAL `WorkflowEnvironment` (legacy single-dict → terminal
  non-retryable `LegacyScheduleArity`; valid 3-arg enters body, no false-positive) + reaper pins.
- Purge `--apply` in-pod: **20 terminated, 0 failed**. Running `RunWorkflow` count now **0**.
- 0 `missing 2 required` / `RestrictedWorkflowAccessError` since purge.
- Worker restart baseline (T=21:01): p4qpz=1, xmkg5=2 (from startup ~50min before purge). Re-verify 0 new
  restarts over 10min during Stage 2. Full post-deploy gate re-checked in Stage 4.

## NOT done in Stage 1 (by design)
- Did NOT deploy (Stage 4 ships the shim via `deploy-fast.sh`). The purge already cleared live churn.
- Did NOT commit/push (orchestrator commits after the Stage-4 security scan, or per-stage if preferred).

## For Stage 2
- Worker no longer restart-loops on orphan churn. S3 env on the worker: `AGENTOPS_S3_ENDPOINT=http://minio.ho-agentops-infra.svc.cluster.local:9000`,
  `AGENTOPS_S3_BUCKET=agentops-artifacts`; access/secret keys come from the `agentops-worker-secret`
  (`AGENTOPS_S3_ACCESS_KEY`/`AGENTOPS_S3_SECRET_KEY` — read via `kubectl exec deploy/agentops-worker -- printenv`). Workspace via `WORKSPACE_DIR` (services/api/config).
- PG test harness: `AGENTOPS_TEST_PG_URL` from `tmp/.test_pg_url` (postgres port-forward on :5433).
