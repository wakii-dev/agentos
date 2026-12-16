"""Why the Cowork host parks a browser job instead of failing it — and that a person can clear each.

The host (`apps/cowork/src-tauri`: `jobs::MANUAL_INPUT_REQUIRED`, `job_queue::QUEUE_TIMEOUT` /
`QUEUE_FULL`) reports a job `degraded` with one of these:

* `manual_input_required` — the page asked for a one-time code only the person can type and
  nobody typed it in time. They are signed in, so this is not `login_required`.
* `queue_timeout` / `queue_full` — the machine's browser stayed busy with other jobs for the
  whole wait the job was allowed, or the line was already full.

`folder_needed` is the server's own: a `file_list` step was queued before its person chose a
folder (`folder_jobs`). It is NOT in `PARKED_REASONS` — a plain retry has no folder to send;
choosing one in Cowork is what starts it.

Each of the three above is cleared by the person running the step again, so each is in
`jobs.RESOLVABLE_DEGRADE_REASONS` (`requeue` refuses a reason outside it, and a parked job nobody
can put back would sit until its deadline). Imports nothing, so `jobs` can read it at import time.
"""
from __future__ import annotations

DEGRADE_MANUAL_INPUT_REQUIRED = "manual_input_required"
DEGRADE_QUEUE_TIMEOUT = "queue_timeout"
DEGRADE_QUEUE_FULL = "queue_full"
DEGRADE_FOLDER_NEEDED = "folder_needed"

#: Why a ``file_list`` job waits for a (new) folder: none yet, the grant or the folder is gone,
#: or this one cannot be listed (``folder_jobs.rs::listing``). Picking one is the only way on.
FOLDER_REASONS: frozenset[str] = frozenset({
    DEGRADE_FOLDER_NEEDED, "grant_miss", "folder_unreadable", "file_name_unreadable",
    "too_many_files",
})

PARKED_REASONS: frozenset[str] = frozenset({
    DEGRADE_MANUAL_INPUT_REQUIRED,
    DEGRADE_QUEUE_TIMEOUT,
    DEGRADE_QUEUE_FULL,
})
