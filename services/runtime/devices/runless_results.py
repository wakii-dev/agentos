"""Where the outcome of a run-less machine job lands (spec teach-recorded-workflow-e2e
D-6 / D-11). The gateway's report path (``/internal/edge/jobs/{id}/report``) calls
:func:`settle` in the SAME transaction as ``jobs.report`` — the evidence row and the
job row cannot disagree — and :func:`follow_up` after commit for the notices (a
notice reads committed rows and must never roll a report back).

A shift's job (``replay_web`` …) is untouched here: its waiter is the
``edge_dispatch`` activity, which polls the row.

The two rows stay in step for the job's whole life: ``jobs_transitions.requeue`` refuses
a run-less job (a retry is a NEW test replay / check, so a later outcome can never land
on an already-settled row), and a run-less job that expires settles here too, in the
expiry's own transaction (``jobs_transitions._degrade_overdue``).
"""
from __future__ import annotations

import logging
from typing import Any

from . import replay_test_ingest, session_probe

logger = logging.getLogger("agentos.runtime.devices.runless_results")


def settle(store: Any, connection: Any, job: dict) -> dict:
    """Settle the linked row of a ``replay_test`` / ``session_probe`` job. Returns the
    follow-ups (``{"notify_probes": [probe_id…], "teach_events": [event…]}``) for
    :func:`follow_up`."""
    kind = job.get("kind")
    if kind == "replay_test":
        event = replay_test_ingest.ingest(store, connection, job)
        return {"notify_probes": [], "teach_events": [event] if event else []}
    if kind == "session_probe":
        return {"notify_probes": session_probe.ingest(store, connection, job),
                "teach_events": []}
    return {"notify_probes": [], "teach_events": []}


async def follow_up(store: Any, followups: dict) -> None:
    """Send the notices :func:`settle` asked for. Best-effort: ``login_notice`` never
    raises for a delivery fault, and nothing here changes a job or a probe result."""
    from ..teach_events import publish
    from .login_notice import notify_probe

    for event in followups.get("teach_events") or []:
        publish(event)  # test_replay.done → Portal + Cowork teach stream (R-1)
    for probe_id in followups.get("notify_probes") or []:
        await notify_probe(store, probe_id)


__all__ = ["follow_up", "settle"]
