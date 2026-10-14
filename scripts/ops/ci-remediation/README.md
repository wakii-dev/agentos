# CI remediation — `RunWorkflow.run() missing 2 required positional arguments`

Runbook + scripts to bring a deployed environment back to a clean state after the
Temporal worker crash-loops with:

```
TypeError: RunWorkflow.run() missing 2 required positional arguments: 'workflow_def_id' and 'inputs'
```

## Why this happens (it's stale DATA, not the latest build)

An old `activate_flow` Schedule started `RunWorkflow` with `args=[payload]` (ONE dict)
against the 3-arg `run(self, run_id, workflow_def_id, inputs)`. Those orphan workflow
executions live in **Temporal's own datastore** — rebuilding/redeploying app code does
**not** clear them. Temporal keeps replaying them and the worker crashes on the arity
mismatch (workflow-task failures have no retry cap → it churns forever).

The current code already creates the **correct** schedule (`ScheduledRunWorkflow`,
3-arg path), so no new bad data is produced — this is a one-time cleanup of the stale
Temporal state.

## What the scripts do

| File | Role |
|------|------|
| `ci_remediation.sh` | Orchestrator: pre-flight → migrate schema → Temporal cleanup (dry-run → apply) → restart worker → verify. |
| `ci_temporal_cleanup.py` | The Temporal cleanup itself (runs inside a worker pod). Terminates only legacy `<3-arg` `RunWorkflow` executions + deletes only schedules that fire `RunWorkflow` directly. |

## Safety

- **Dry-run by default.** Nothing is terminated/deleted until you pass `APPLY=1`.
- **Only legacy items are touched.** Valid runs (3-arg) and valid schedules
  (`ScheduledRunWorkflow`) are listed as `ok` and left untouched.
- **Schema migration is idempotent** (`IF NOT EXISTS`) and gated (non-zero exit aborts
  before any restart) — safe to re-run.
- Reads the DB DSN / Temporal host from the pod env; never prints secrets.

## How to run

```bash
# 1. Point kubectl at the target cluster, then from this directory:
chmod +x ci_remediation.sh
./ci_remediation.sh                 # migrate + DRY-RUN cleanup (lists legacy, deletes nothing)

# 2. Review the "LEGACY" entries in the output. If correct, apply for real:
APPLY=1 ./ci_remediation.sh         # terminate + delete + restart worker + verify

# If the namespace differs from the default (ho-agentops):
NS=<your-namespace> APPLY=1 ./ci_remediation.sh
```

## Config (env overrides)

| Var | Default | Meaning |
|-----|---------|---------|
| `NS` | `ho-agentops` | app namespace |
| `API_DEPLOY` | `agentops-api` | deployment used for migrate + verify |
| `WORKER_DEPLOY` | `agentops-worker` | deployment that runs the cleanup + gets restarted |
| `APPLY` | `0` | `0` = dry-run cleanup only · `1` = apply + restart |

The Temporal host + namespace are resolved inside the pod via the app config
(`services.api.config`), so they match the worker automatically — no extra env needed.
The cleanup's apply mode is a CLI flag (`python - --apply`), not an env var.

## Scope / caveats

- Fixes the **Temporal arity crash + schema drift** only.
- Does **not** address unrelated symptoms (e.g. a browser-capture WebSocket `1006`
  disconnect — that is an ingress/pod-health issue, diagnose separately).
- Validated end-to-end in dry-run mode against a live Temporal (temporalio 1.29):
  correctly skips valid 3-arg runs and `ScheduledRunWorkflow` schedules.
