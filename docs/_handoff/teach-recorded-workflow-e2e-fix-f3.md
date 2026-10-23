# teach-recorded-workflow-e2e — fix F3: device1 lane takes the first leased job (agent teach_f3)

Source: `docs/_handoff/teach-recorded-workflow-e2e-final-measure-2.md` §3 + ledger row P2 "device1 takes the first
leased job without checking its run" (29/35 ×4).

## Root cause (by layer — test harness, not product)
- Outbox lease scope (`services/runtime/devices/jobs.py:319-329`): a machine leases `status='queued' AND (device_id = ?
  OR (device_id IS NULL AND user_scope = ?))`, oldest first, only for live runs (`live_run_sql`).
- device1's last check (O-1r) starts a run AFTER revoking its machine ⇒ that job stays `queued`, `device_id NULL`, run
  `running`. The next device1 run's fresh machine (same user `finance.lead`) leases it first at O-3; the lane's
  `drain_job` returned whatever arrived ⇒ the lane's own job is never handled ⇒ waits expire ⇒ cascade (4408).
- Why not caught: `drain_job` / `Machine.expect("job")` never compared `job.run_id` with the run the scenario started,
  and the lane never settled its own leftovers.

## Fix (lane only, public API only — no DB writes)
1. **Settle leftovers** at lane start AND teardown: the lane user's live runs of `wf_device_sample`
   (GET `/runs`, initiator-scoped; statuses `running|awaiting_approval|awaiting_login`) are cancelled with
   `POST /runs/{run_id}/cancel` (finance.lead holds `runs.manage` via `finance.tax_lead`). The product then settles the
   job: lease transaction `settle_ended` + cancelled `edge_dispatch` activity → `edge_jobs.status='cancelled'`.
2. **Accept only own jobs**: new opt-in hook `Machine.accept_job` (lib) runs before the host enforcer. device1 installs
   `RunLedger.accept`: only a job whose `run_id` == the run the current scenario started is processed. A foreign job of
   the lane's workflow (stale own run or leftover) ⇒ its run is cancelled via the API; any other foreign job is left
   untouched (no report) and listed at teardown. Default `None` ⇒ every other lane keeps old behaviour.

## Files changed
- `scripts/e2e/device_e2e_runs.py` (new, 121 LOC): `own_live_runs`, `cancel_run` (200 ⇒ True, 409 ⇒ False, else
  raise — fail loud), `settle_leftovers`, `RunLedger{start, accept, settle}`.
- `scripts/e2e/device_e2e_lib.py` (+9): `Machine.accept_job` field + the gate in `Machine.expect`.
- `scripts/e2e/device_e2e.py`: all 6 `L.start_run` → `ctx["runs"].start`; hook installed at O-1; start/teardown
  settle; teardown failure recorded as a FAIL row (not swallowed); 3 now-unused locals removed (ruff F841).
  Check count unchanged on a clean run (35); +1 FAIL row only if teardown cancel fails.

## Verification (offline; no kind)
- `py_compile` on the 3 files + every importer of `device_e2e_lib` (device_recon_e2e, mcp_onboarding_{e2e,confirm},
  teach_recorded_{host,e2e,run,api,teach}, intent_chat_e2e, device_e2e_policy): OK.
- `ruff check` (3 files): All checks passed. `scripts/secret-scan.sh` on the 3 files: BLOCK=0 WARN=0 → CLEAN.
- Self-test (scratchpad `…/scratchpad/f3/selftest.py`, fake HTTP + fake socket): start-settle cancels only the
  live leftover of `wf_device_sample` (not a terminal run, not another workflow); `expect("job")` skips a stale own-run
  job (run cancelled via API) and a foreign-workflow job (untouched, nothing reported), returns the scenario's job;
  without the hook the first leased job is taken (old behaviour = the bug, other lanes unchanged); teardown cancels
  the lane's own live run. Result: `SELFTEST OK`.
- NOT verified: a real device1 run on kind (orchestrator's measurement, under the kind mutex).

## Decisions
- Cancel via `POST /runs/{id}/cancel` rather than any job-level route: no public job-cancel route exists
  (`routes_devices.py` has only `/devices/jobs/{id}/retry` + `/waiting`), and ending the run is the product's own
  settle path. Internal `/internal/edge/*` routes are gateway-only; lanes never used them.
- Foreign jobs of other workflows are never cancelled by this lane (it must not end someone else's work).

## Debt / requests
- P3 (for ledger): other lanes using `L.Machine.expect("job")` (device_recon_e2e, mcp_onboarding_*, teach_recorded_host)
  take the first leased job as well; they can opt in with `machine.accept_job = RunLedger(...).accept` if they show
  the same poisoning. Not changed here (files not owned).
