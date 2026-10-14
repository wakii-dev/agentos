# UC10-Succeed Hardening — DONE

> Goal: a real file-based UC10 (FAF001 đối-soát) run reaches `succeeded`/`blocked@approval` on the kind cluster,
> correct result, no silent green. **ACHIEVED.**
> Branch `harden/uc10-succeed` → **MR #261** to `ci`. SDD: `docs/design/uc10-succeed-hardening.html`. Plan: `docs/plans/uc10-succeed-2026-06-19.html`.

## Result (verified on the cluster)
- **Run `run_9938dbcde09c4164` → `status = awaiting_approval`** (the accepted `blocked@approval` terminal; approval pending at `governance_gate_resubmit`).
- **All 7 pipeline steps display `succeeded`**: resolve_inputs → transform_cqt → transform_bi → detect → reconcile → report → governance_gate_resubmit.
- **Đối-soát result = 10108 matched, 1 lệch** (matches the shipped expectation; `DS_HD_Lech.xlsx` 5163 B byte-identical to the prior verified run).
- **Artifacts**: DS_HD_Lech, HD_CQT_Loi, HD_BCBH_Loi (registered + in S3 `runs/{id}/`).
- **Workers: 0 restarts** through the run (incl. an HPA-scaled 3rd replica).
- **Cross-replica materialization proven**: S3 holds `runs/{id}/sources/*` (7 uploads) + `runs/{id}/stash/*` (df_bi/df_cqt/gap/logic/recon/unissued pickles + DS_HD_Lech); worker log `Downloaded s3://…/stash/_stash_df_bi.pkl`.

## Root causes found + fixed (root-cause, architecture-respecting, PG-only)
| # | Commit | Root cause | Fix |
|---|--------|-----------|-----|
| R1 | `73eccb0` | 20 legacy orphan `RunWorkflow` execs (sandbox-poison + arity class) wedged Running, retrying workflow-tasks forever → worker churn | Idempotent purge janitor (`scripts/ops/purge_legacy_orphan_runs.py`, --dry-run/--apply; cleared the 20) + defensive non-retryable arity shim in `RunWorkflow.run` (determinism-safe, no patch gate) |
| R2 | `3125a1b` | `/uploads` writes to the API-pod local FS; the transform runs on a different worker replica → file-not-found | `_s3.download_from_s3`/`materialize_run_source`/`persist_uploaded_sources`; persist-on-start in `start_run` (fail-loud → HTTP500); transforms materialize before pandas read |
| R3 | `a1319b0` | worker helm resources throwaway-divergent (1Gi limit → OOM risk) + liveness too tight for slow startup | helm worker request 1Gi/limit 4Gi + `startupProbe` (200s) fronting liveness |
| I1 | `05e05b4` | single asyncio loop served `/health` + a GIL-bound 35MB transform + ~57s startup → `/health` starved → SIGKILL exit137 → restart loop → migration-lock race (exit1) | **`/health` on a dedicated OS thread** (ThreadingHTTPServer) started before `all_activities`; `_prewarm_heavy_imports()` at startup |
| I2 | `05e05b4` | residual probe pressure | startupProbe 40 (200s), liveness 10 (100s) — defense-in-depth |
| I3 | `05e05b4` | intermediate pickle stash local-per-worker → `detect` FileNotFoundError `_stash_df_cqt.pkl` on another replica | `_stash` uploads to `runs/{id}/stash/`; `_load(path, ctx)` downloads-if-absent (7 callsites); reconcile uploads DS_HD_Lech, write_reports materializes it |
| I4 | `05e05b4` | `jsonsafe_outputs` coerced dict VALUES not KEYS; a `type`-object key broke `step_finished` JSON write → false-red (succeeded steps shown failed) | `_safe_key()` stringifies non-JSON-valid keys (JSON-faithful) |

Plus prerequisite `0402164` (WORKSPACE_DIR + data-activity timeouts) + plan + UC10/UC11 e2e — not yet in `ci`, carried by this MR.

## Tested
- New: `test_uc10_arity_shim` (8), `test_uc10_s3_materialization` (11), `test_uc10_jsonsafe_keys` (4).
- Regression: 88 passed / 1 skipped on the PG harness.
- Senior review (W4): **APPROVED** (0 P0/P1, scope 100%, tech-fresh: temporalio 1.27.2 / boto3 1.43.11 / k8s probes GA). Security scan (W5): **CLEAN**.

## Auth & gates (nothing to revert)
- Auth: real Keycloak password-grant JWT (public client `agentops-web`, `finance.lead`/`demo`, chain `fptshop`) minted in-pod — **no `AGENTOPS_DEV_AUTH` toggle**.
- Dataset gate: passed via `inputs.dataset_kind=synthetic` — **no env toggle**.
- Worker deployment is helm-owned again (the prior throwaway `kubectl set` was cleared by a delete+recreate).

## Cluster state notes
- `finance.tax_reconciliation.v2` (fptshop) was **un-archived (status=active)** to run it; left active (now proven working). Re-archive if the demo should be hidden: `UPDATE workflows SET status='archived' WHERE id='finance.tax_reconciliation.v2'`.
- HPA may have scaled worker to 3; it self-reverts to min 2.
- Deploy lesson: a `:dev` image tag + `helm upgrade` with no template change does NOT restart pods → `kubectl rollout restart` to pick up a rebuilt image (applies to api + worker).

## Follow-ups (out of scope, flagged)
- Pre-existing non-fatal seed WARNING: agent `display_name 'Agent Fetch Report'` fails the persona-naming rule → registry falls back to the hardcode roster (no run impact).
