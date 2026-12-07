"""Why the Cowork host parks a browser job instead of failing it — and that a person can clear each.

The host (`apps/cowork/src-tauri`: `jobs::MANUAL_INPUT_REQUIRED`, `job_queue::QUEUE_TIMEOUT` /
`QUEUE_FULL`) reports a job `degraded` with one of these:

* `manual_input_required` — the page asked for a one-time code only the person can type and
  nobody typed it in time. They are signed in, so this is not `login_required`.
* `queue_timeout` / `queue_full` — the machine's browser stayed busy with other jobs for the
  whole wait the job was allowed, or the line was already full.

Each is cleared by the person running the step again, so each is in
`jobs.RESOLVABLE_DEGRADE_REASONS` (`requeue` refuses a reason outside it, and a parked job nobody
can put back would sit until its deadline). Imports nothing, so `jobs` can read it at import time.
"""
from __future__ import annotations

DEGRADE_MANUAL_INPUT_REQUIRED = "manual_input_required"
DEGRADE_QUEUE_TIMEOUT = "queue_timeout"
DEGRADE_QUEUE_FULL = "queue_full"

PARKED_REASONS: frozenset[str] = frozenset({
    DEGRADE_MANUAL_INPUT_REQUIRED,
    DEGRADE_QUEUE_TIMEOUT,
    DEGRADE_QUEUE_FULL,
})
