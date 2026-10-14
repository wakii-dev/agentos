# UC10-Succeed Hardening — Execution Prompt

> Auto-generated from plan: `docs/plans/uc10-succeed-2026-06-19.html`
> Stages: 4 | Goal: a REAL file-based UC10 (FAF001 đối-soát) run reaches `succeeded` on the deployed cluster.
> Include rules from `.kiro/steering/PROMPT_TEMPLATE.md` (W1–W6) + `workflow.md` + `infrastructure.md` + `deploy.md`.

## TASK
Patch the deployed runtime — **root-cause, architecture-respecting, respecting existing codebase patterns** — until a real UC10 tax-reconciliation run over the real FAF001 files completes to `succeeded` (or `blocked` at the resubmit-approval HITL with the đối-soát report already produced) on the kind cluster, with the correct discrepancy result and NO silent green.

## WORKING DIR
`/Users/koi/Documents/workspaces/frt-aix-bo`

## CONTEXT (≤5 lines)
- Reconcile logic is PROVEN correct on real UC10 data (TaxReconciler: 10108 matched, 1 lệch = shipped `DS_HD_Lech.xlsx`).
- Already FIXED (`harden/runtime-reliability` `0402164`): hardcoded `/root` workspace → `WORKSPACE_DIR`; data-activity timeouts 30s/10min → 15min/30min.
- Three root causes remain (see plan): **R1** legacy orphan `RunWorkflow` arity firings flood + crash the worker (liveness restart loop); **R2** uploaded source files aren't delivered to multi-replica workers (no S3→workspace download); **R3** worker under-resourced / liveness too tight for real-volume CPU.
- UC10 data: `docs/requirements/af/fptshop/cqt/{bi_faf001_17052026.csv, cqt_hddt_0..2, cqt_mtt_0..2}.xlsx`; workflow `finance.tax_reconciliation.v2` (fptshop, archived — un-archive to run); user `finance.lead`/`demo`.

## CONSTRAINTS (respect the codebase — do NOT drift)
- **Root-cause only.** No band-aids, no masking, no silent green. Each patch traces to a root cause in the plan; if a run reveals a NEW layer, re-diagnose its root cause before patching.
- **Architecture-respecting:** use the existing seams — `services.api.config` for any new env (NO scattered `os.environ`); the existing `s3`/`artifact_data` `get_object`/`put_object` client for S3; the existing `_reap_orphan_schedule`/retry-policy seams in `workflow.py`; Temporal Python SDK 1.x idioms (Context7-verify). PG-only (`infrastructure.md`) — never create SQLite.
- **Config in helm, not runtime:** worker memory/probe changes go in `infra/helm/agentops-worker/templates/{deployment,hpa}.yaml` + `values.yaml` (a prior session's `kubectl set env/resources` were throwaway). Redeploy via `./scripts/deploy-fast.sh --helm worker` when values/templates change (`deploy.md §2`).
- **E2E on the kind cluster only** (`deploy.md §11`): redeploy before testing; verify pods/routing/logs; don't trust pytest alone.
- **Commit hygiene:** small commits, `.githooks/pre-commit` must pass CLEAN (secret/PII + code-health, no `--no-verify`); branch `harden/uc10-succeed` off `ci`; security-scan sub-agent before push (`W5`).

## EXECUTION — 4-STAGE CHAIN
> ⚠️ Orchestrator prompt. Run each stage as a blocking `subagent` DAG. Each agent runs Context7 validation (W1) + writes the SDD section (W2: `docs/design/uc10-succeed-hardening.html`) alongside code. Verify the exit gate by command before proceeding (W3).

---

### Stage 1 — R1: kill the orphan-arity worker flood (P0)
**Sub-agent (runtime):**
- **Diagnose live:** connect the Temporal client in-pod; list schedules + running `RunWorkflow`/`ScheduledRunWorkflow` whose id matches a cron-firing pattern (`run_wf_<hex>-<ISO>`, `sched-run-…`); confirm the `RunWorkflow.run() missing 2 required positional arguments` source (legacy `args=[payload]` schedules pre-`ScheduledRunWorkflow` bootstrap, `workflow.py:1924`).
- **Root-cause fixes:** (a) idempotent **purge** ops script (`scripts/ops/`): delete legacy orphan schedules + terminate their stuck executions (reuse `ScheduleHandle.delete()`). (b) **Defensive arity shim** in `RunWorkflow.run` (`workflow.py:1738`): if invoked with the legacy single-dict payload, raise a NON-RETRYABLE `ApplicationError(type="LegacyScheduleArity")` (so a stray legacy firing fails fast + is non-retryable, never crashing activation in a restart loop). (c) extend the orphan reaper to also self-cancel a firing whose schedule no longer maps to a live workflow.
- **Context7:** Temporal Python SDK 1.x — `Client.list_schedules`, `ScheduleHandle.delete`, `list_workflows`, `WorkflowHandle.terminate`, `ApplicationError(non_retryable=True)`.
- **Key files:** `services/runtime/workflow.py` (RunWorkflow/ScheduledRunWorkflow/_reap_orphan_schedule/_retry_policy_for), `services/runtime/ai/activate_flow.py` (schedule create), `services/tests/`.
**Exit gate:** unit test for the arity shim (legacy 1-dict payload → non-retryable, no crash); after deploy + purge, worker `RESTARTS` stays 0 over 10 min AND `kubectl logs deploy/agentops-worker --since=10m | grep -c "missing 2 required"` == 0.
**Handoff:** `docs/_handoff/uc10-stage-1-done.md` (purge script path, shim behavior, worker-stability evidence).

---

### Stage 2 — R2: S3 source-materialization so any worker reads uploaded files (P0)
**Reads:** `docs/_handoff/uc10-stage-1-done.md`. **Assumes done:** worker no longer restart-loops.
**Sub-agent (runtime):**
- **Root-cause fix:** uploaded sources must be worker-agnostic. On run start (or in `resolve_tax_inputs`), persist the provided `bi_file`/`cqt_files` to S3 at `runs/{run_id}/sources/<name>` (existing `upload_to_s3`), and in the consuming activity (`transform_bi`/`transform_cqt`/`fetch_*` reuse path) **download from S3 to the local workspace if the local path is absent** (reuse the `s3.get_object` seam from `services/runtime/specs/artifact_data.py`). Keep the local-reuse fast path. This makes a file uploaded once readable on any replica — the product's intended shape.
- **Context7:** boto3/minio `get_object`/`put_object` (whichever the repo's S3 client uses) — current API.
- **Key files:** `services/runtime/activities/live_fetch.py` (`resolve_tax_inputs`, `fetch_*`, `_workspace`, `upload_to_s3`), `services/runtime/activities/tax.py` (`transform_*`), the S3 client module.
**Exit gate:** an integration test (real MinIO or mocked S3) proving a source uploaded to S3 is materialized to a DIFFERENT worker's workspace; with worker at ≥2 replicas, a run reading `inputs.bi_file/cqt_files` no longer fails file-not-found.
**Handoff:** `docs/_handoff/uc10-stage-2-done.md` (the materialization seam + test).

---

### Stage 3 — R3: worker resources + liveness for real-volume CPU (P1, helm)
**Reads:** `docs/_handoff/uc10-stage-2-done.md`.
**Sub-agent (infra):**
- **Root-cause fix (helm only):** in `infra/helm/agentops-worker/templates/deployment.yaml` + `values.yaml`: raise worker memory request/limit to fit a 35MB-CSV pandas transform (e.g. request 1Gi / limit 4Gi — justify from observed ~625Mi spike + headroom); widen liveness `timeoutSeconds`+`failureThreshold` so a busy-but-healthy worker isn't reaped; confirm the `/health` server runs as an independent asyncio task and CPU activities use `_to_thread` (don't block the loop). Adjust `hpa.yaml` memory target if it thrashes.
- **Context7:** k8s probe + HPA fields (current apiVersion).
**Exit gate:** `helm`-deploy the worker; under a real-volume transform the worker stays Ready (no liveness kill) and does not OOM (`kubectl top` < limit). No `kubectl set` runtime overrides — all in helm.
**Handoff:** `docs/_handoff/uc10-stage-3-done.md`.

---

### Stage 4 — UC10 real run to `succeeded` + Senior Review + Security Scan
**Reads:** all prior handoffs.
**Orchestrator (NOT a sub-agent for the run loop — drive directly so you can re-diagnose):**
1. `./scripts/deploy-fast.sh --helm api worker` (ship Stage 1–3). Verify pods Ready, routing 200 (`deploy.md §11.2`).
2. Toggle the dataset gate for production data: `AGENTOPS_AI_SYNTHETIC_ONLY=false` (revert after) OR submit with `metadata.dataset_kind` per `dataset_gate.py`.
3. Upload the real UC10 files to S3 for the run (Stage-2 seam), un-archive `finance.tax_reconciliation.v2`, `POST /api/runs` (chain=fptshop, tu_ngay/den_ngay=17/05/2026, `inputs.bi_file`/`cqt_files`).
4. **Monitor to terminal.** If it fails or stalls: read the worker logs + run error, **identify the NEW root cause, patch it (root-cause, respect codebase), redeploy, re-run — LOOP until the exit gate.** Each iteration: append the finding + fix to the SDD. Do NOT mask to force green.
5. **Verify:** `transform→detect→reconcile→report` steps SUCCEED; the `DS_HD_Lech` report artifact exists; discrepancy count ≈ the shipped expectation (1 lệch on 17/05/2026); a final `blocked` at resubmit-approval HITL is acceptable. A missing/empty source must still fail loud.

**Senior Review (W4 — spawn 1 sub-agent, opus):**
```
TASK: Senior review + patch + boundary-shape + tech-freshness over Stages 1–3 + the run path.
FILES: all changed (workflow.py, live_fetch.py, tax.py, S3 client, helm worker, scripts/ops, tests).
PLAN: docs/plans/uc10-succeed-2026-06-19.html   SDD: docs/design/uc10-succeed-hardening.html
CHECK: correctness/edge cases; boundary shape (S3 key ↔ local path; arity shim ↔ retry policy type strings;
       helm probe/resource values ↔ real workload); error handling (no new bare excepts masking); Context7
       freshness (Temporal 1.x, S3 client, k8s probe); scope (R1/R2/R3 each code+test+wired). NO silent green.
Fix findings directly [P0]–[P3]; rerun affected tests on PG + the real run; loop until 0 P0–P1.
```
**Security Scan (W5):** scan the full diff (secrets/PII/internal-infra) before push — BLOCK on any finding.

**Exit gate (FINAL):**
- [ ] Worker stable (0 restarts/10min, 0 arity-flood log lines).
- [ ] A real UC10 run reaches `succeeded` (or `blocked`@approval with the report produced) — đối-soát discrepancy ≈ expected; verified on the UI run-detail + `GET /api/runs/{id}` + the artifact.
- [ ] All new tests pass on PG; existing suite not regressed.
- [ ] Senior review APPROVED (0 P0–P1); security scan CLEAN.
- [ ] SDD complete; helm-only infra changes; branch `harden/uc10-succeed` pushed + MR → `ci`.
- [ ] Cluster restored (gate reverted, replicas/HPA sane, throwaway files cleaned).

**Handoff:** `docs/_handoff/uc10-succeed-done.md` — the run_id that succeeded, the đối-soát result, every root cause found+fixed across iterations.

## ORCHESTRATOR INSTRUCTIONS (Variant A — Kiro CLI)
1. Re-read the plan (`W6`). Branch `harden/uc10-succeed` off `ci`.
2. Run Stage 1 via `subagent` (blocking, opus). Each sub-agent prompt MUST say: "Context7-verify the APIs before coding; root-cause only; respect existing seams; PG-only; no silent green."
3. Verify each stage's exit gate by command + scope check (`W3`). PASS → write handoff → next stage. FAIL → fix in-context, re-verify, never skip.
4. Stage 4 is an ITERATION LOOP: deploy → run → if not at exit gate, diagnose the NEXT root cause → patch → redeploy → re-run. Keep looping (the run will peel layers; this is expected). Cap: if the SAME hard blocker recurs ≥3× despite distinct root-cause attempts, write it up in the handoff with evidence + what would unblock it, and stop that lane (per the completion standard) — otherwise keep going to green.
5. Stage 4 ends with senior review (W4) + security scan (W5) before push.

## ERROR RECOVERY
- Run fails/stalls → read worker logs + `GET /api/runs/{id}` error → name the root cause → patch at the seam → `deploy-fast --helm` → re-run. Append to SDD.
- Worker churn returns → re-purge orphans (Stage-1 script) + check the arity shim shipped.
- Context approaching limit → write progress to the current handoff + resume point, continue.
- File-not-found on a replica → Stage-2 S3 materialization regressed; fix before re-run.

## FINAL EXIT CRITERIA (source of truth = plan §3)
A real UC10 file-based run on the cluster reaches `succeeded`/`blocked@approval` with the correct đối-soát result, no silent green; worker stable; tests green; senior review APPROVED; security CLEAN; SDD done; MR open to `ci`; cluster restored.
