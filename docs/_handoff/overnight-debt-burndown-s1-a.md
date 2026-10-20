# overnight-debt-burndown — S1-a: device-job lifecycle (I-2, TD-0596, TD-0601, TD-0604, TD-0605)

> Spec `docs/specs/overnight-debt-burndown.html` · branch `feat/v3-tax-recon-onboarding` · 2026-10-20 · no commit.

## The one rule (Orchestration tier)

A job is live only while its run is live (`runs.status` not in `succeeded/failed/cancelled`) **and** `timeout_at` is ahead.
It is defined once, in `devices/jobs_transitions.py` (`run_ended_sql` / `live_run_sql` / `settle_ended` / `settle_for_run` / `job_lifecycle`).
Every reader of the outbox applies it: lease, resume, the waiting list, and `edge_dispatch`.
A run with status `degraded` counts as live on purpose, so its jobs can still be requeued.

## Files changed

| File | Change |
|---|---|
| `services/runtime/devices/jobs.py` | 500 → 436 lines. The transitions moved out and are re-exported. `lease_next` settles dead-run jobs in its own scope, then selects only live-run jobs. |
| `services/runtime/devices/jobs_transitions.py` (new, 228) | Holds `requeue`, `cancel_for_device`, `expire_overdue` (moved here), plus the new `settle_for_run`, `run_has_ended` and `job_lifecycle`. |
| `services/runtime/devices/channel_seq.py` | `resume` settles and never re-sends a dead run's leased job. |
| `services/runtime/activities/edge_dispatch.py` | 489 → 422 lines. On every attempt and every poll it runs `job_lifecycle`. An ended run queues nothing. On activity cancel it settles the run's jobs. |
| `services/runtime/activities/_edge_outcome.py` (new, 151) | The error types, wait states, and `raise_for`, which raises the non-retryable `EdgeRunEnded` and `EdgeJobExpired` (the latter names its cause). Re-exported by `edge_dispatch`. |
| `services/api/routes_devices.py` | `/devices/jobs/waiting` adds the clauses `timeout_at > NOW()` and live run. |
| `services/tests/test_de_job_lifecycle.py` (new, 228) | 11 tests. |

No migration and no gateway change: the gateway delivers only what `lease` and `resume` return.

## Root cause per item

- **I-2.** `lease_next` and `resume` never read `runs.status`, so a cancelled or failed run's queued or leased job was still delivered.
- **TD-0596.** Nothing enforced `timeout_at` (`expire_overdue` had no caller). Past the deadline, `edge_dispatch` raised the retryable `EdgeStepWaiting` forever under `max_attempts: 0`.
- **TD-0601.** The waiting list filtered only `status='degraded'`. It had no run join and no deadline check.
- **TD-0605.** With zero linked machines the step waited by design (O-5), but the wait had no bound. It is now bounded by `timeout_at`, and the error then reads "không có máy nào đang liên kết (máy cũ đã bị thu hồi…)".
- **TD-0604.** `jobs.py` was at 500/500 lines. It is now split.

## Tests (PG 5434, `-n 0`)

- Before the fix, the new file failed: `11 failed, 1 warning in 5.80s`.
- After the fix, the whole device suite (15 files) passed: `246 passed, 1 warning in 68.03s`.
- Each fix was reverted in turn, and each revert turned tests red:
  - lease → 4 failed;
  - resume → 1 failed;
  - waiting list → 1 failed;
  - dispatch → 4 failed.
- `ruff`: clean.

## Not done or not verified

- **No eager settle at the run-terminal seam.** `store.set_run_status` is outside my ownership. `routes_runs.py` (400/400) and `workflow.py` (at its ceiling of 2561) cannot grow.
  - Correctness does not depend on this: every reader checks `runs.status` live.
  - Dead rows are physically settled at the next lease, resume or dispatch poll, or when the activity is cancelled.
  - Suggested follow-up: call `jobs_module.settle_for_run` inside `Store.set_run_status` when a terminal status is written.
- **Not handled:** a Temporal terminate that never wrote `runs.status` stays live until `reap_stale_runs` runs.
- **Not run:** the device1 lane re-run through the ingress (S3).
- **Stale comment:** `ai/device_step.py:57-61` says the job deadline bounds the retries. That is now true, and the comment was left unchanged (not my file).

## TD status

These items are now **Done**: I-2, TD-0596, TD-0601, TD-0605, and the `jobs.py` part of TD-0604. The `channel.rs` split and the `.rs` guardrail in TD-0604 remain **Open**.
