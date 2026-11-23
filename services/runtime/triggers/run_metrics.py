"""Run-end count of ``agentos_factory_runs_total`` (factory R-17 / T-7, B-gate request 2).

The run doors count ``started`` / ``refused`` (chat, schedule, ticket, handoff); this
module counts how the run ENDED, once, at the terminal status write of the
``set_run_status`` activity (``workflow.py``). ``trigger`` is derived from what the
door stamped on the run row — the one place every door writes:

=====================  ==========
inputs ``_trigger``    its ``kind`` (``ticket`` / ``chat``; server-owned, #2201)
``runs.initiator``     trigger
=====================  ==========
``ticket_poll``        ticket
``handoff``            handoff
``scheduler``          schedule
inputs ``plan_hash``   chat (``intent.dispatch`` stamps it)
anything else          manual (``POST /runs`` — the person's username)
=====================  ==========

Exactly once: counted only on the transition from a NON-terminal to a terminal status
(an idempotent retry of the same write, or a late write the store's terminal guard
rejects, does not count). Outcome: ``succeeded`` ⇒ ``succeeded``; ``failed`` /
``cancelled`` / ``degraded`` ⇒ ``failed`` (the run did not achieve its purpose).
Best-effort: a metric never fails the status write (reads are guarded).
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from typing import Any, Iterator

from ..factory_metrics import record_run

logger = logging.getLogger("agentos.runtime.triggers.run_metrics")

TERMINAL_STATUSES: tuple[str, ...] = ("succeeded", "failed", "cancelled", "degraded")
_BY_INITIATOR = {"ticket_poll": "ticket", "handoff": "handoff", "scheduler": "schedule"}


#: ``_trigger.kind`` values that name a door (bounded metric label).
_TRIGGER_KINDS = frozenset({"ticket", "chat", "handoff", "schedule", "manual"})


def run_trigger(initiator: Any, inputs: Any) -> str:
    """Which door started the run (see the module table): the server-owned ``_trigger``
    stamp first (one source), then the initiator, then the ``plan_hash`` of an older row."""
    from ..session_runner_gate import TRIGGER_INPUT_KEY

    if isinstance(inputs, str):
        try:
            inputs = json.loads(inputs)
        except ValueError:
            inputs = {}
    inputs = inputs if isinstance(inputs, dict) else {}
    stamp = inputs.get(TRIGGER_INPUT_KEY)
    kind = stamp.get("kind") if isinstance(stamp, dict) else None
    if kind in _TRIGGER_KINDS:
        return str(kind)
    door = _BY_INITIATOR.get(str(initiator or ""))
    if door:
        return door
    return "chat" if inputs.get("plan_hash") else "manual"


def _run(store: Any, run_id: str) -> dict | None:
    try:
        with store._conn() as conn:
            row = store._fetchone(
                conn, "SELECT r.status, r.initiator, r.inputs_json, r.workflow_id, "
                      "w.worker_id FROM runs r LEFT JOIN workflows w ON w.id = r.workflow_id "
                      "WHERE r.run_id = %s", (run_id,))
    except Exception as exc:  # noqa: BLE001 - observability is best-effort
        logger.warning("run-end metric: cannot read run %s: %s", run_id, exc)
        return None
    return dict(row) if row else None


@contextmanager
def recording_run_end(store: Any, run_id: str, status: str) -> Iterator[None]:
    """Wrap the status write; count the run end after it when it was a real transition."""
    before = _run(store, run_id) if status in TERMINAL_STATUSES else None
    yield
    if before is None or before.get("status") in TERMINAL_STATUSES:
        return
    record_run(worker=before.get("worker_id"), workflow=before.get("workflow_id"),
               trigger=run_trigger(before.get("initiator"), before.get("inputs_json")),
               outcome="succeeded" if status == "succeeded" else "failed")


__all__ = ["TERMINAL_STATUSES", "recording_run_end", "run_trigger"]
