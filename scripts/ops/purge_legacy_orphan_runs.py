#!/usr/bin/env python3
"""Purge the LEGACY stuck ``RunWorkflow`` flood that destabilises the worker (UC10 R1).

Root cause (LIVE-VERIFIED 2026-06-19, 20 stuck ``Running`` ``RunWorkflow`` orphans)
-----------------------------------------------------------------------------------
A cohort of 20 ``RunWorkflow`` executions started 2026-06-11 is wedged ``Running`` and
churns the worker (the worker pods carry restarts). Live re-verification of their
history shows:
  * arity histogram ``{3: 20}`` — ALL were started with the CORRECT 3-arg shape
    (``payload[0]`` is the run_id string), so this is NOT the single-dict arity bug; AND
  * last-event histogram ``{9: 14, 8: 6}`` — every one is STUCK on a failed (9 =
    WorkflowTaskFailed) or timed-out (8 = WorkflowTaskTimedOut) workflow TASK; AND
  * 15 carry the terminal sandbox-restriction failure ``RestrictedWorkflowAccessError:
    Cannot access platform.python_implementation.__call__ from inside a workflow`` (the
    attrs/jsonschema import-time ``platform.python_implementation()`` call inside the
    Temporal sandbox); the other 6 time the task out (no failure message); AND
  * age == 8 days for all.

A workflow-TASK failure has NO max-attempts, so Temporal retries each FOREVER — they
never terminate and drain the worker. The going-forward fix is already in code (the
``specs/__init__`` lazy-import that stops the restricted ``platform`` call, plus the
R1 arity shim for the sibling single-dict class); this script is the ONE-TIME janitor
for the executions that already piled up. It also matches the arity TypeError
signature so it cleans BOTH terminal-workflow-task classes if present.

Safety predicate (conservative — never touches a healthy run)
-------------------------------------------------------------
Terminate a ``Running`` ``RunWorkflow`` ONLY if ALL hold:
  * STUCK: its LAST history event is ``WorkflowTaskFailed`` (9) or
    ``WorkflowTaskTimedOut`` (8) — a healthy run (running a step, awaiting approval,
    awaiting a timer) NEVER has a failed/timed-out task as its latest event; AND
  * age >= ``--min-age-days`` (default 1) — protects a run that JUST hit a transient
    task failure; the real orphans are 8 days old; AND
  * TERMINAL signature: some ``WorkflowTaskFailed`` message matches a known-terminal
    pattern (``platform.python_implementation`` / ``RestrictedWorkflowAccessError`` /
    ``Cannot access ... from inside a workflow`` / the arity ``missing N required
    positional argument`` / ``RunWorkflow.run``) OR the last event is a TIMED-OUT task
    (itself terminal-pathological for our sub-second tasks). ``--require-poison-msg``
    drops the timed-out-only case (strictest: message-proven poison only).

``--dry-run`` is the DEFAULT and terminates NOTHING (lists what WOULD go). ``--apply``
runs ``WorkflowHandle.terminate(reason=...)`` and best-effort deletes any matching
``sched_<id>`` (idempotent; live ``list_schedules`` is already empty → a no-op here).

Run IN-POD (the worker pod has temporalio + cluster DNS + the config SoT)::

    kubectl exec -n ho-agentops deploy/agentops-worker -- \\
        env PYTHONPATH=/app python /tmp/purge_legacy_orphan_runs.py --dry-run

Connection comes from the config SoT (``get_temporal_host`` / ``get_temporal_namespace``)
— NO scattered ``os.environ``. Fail-loud on a connection error; best-effort + idempotent
per execution. Temporal Python SDK API (Context7-verified, /temporalio/sdk-python 1.x):
``Client.connect`` / ``list_workflows(query)`` / ``WorkflowHandle.fetch_history()`` /
``terminate(reason=)`` / ``get_schedule_handle(id).delete()``.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import sys
from datetime import datetime, timezone

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("purge_legacy_orphan_runs")

# Candidate scoping (the per-item predicate below decides what is actually purged).
_QUERY = 'WorkflowType = "RunWorkflow" AND ExecutionStatus = "Running"'
# Known-TERMINAL workflow-task failure signatures: the sandbox-restriction poison
# (attrs→platform.python_implementation) AND the sibling single-dict arity TypeError.
_TERMINAL_FAILURE_RE = re.compile(
    r"platform\.python_implementation"
    r"|RestrictedWorkflowAccessError"
    r"|Cannot access .* from inside a workflow"
    r"|missing \d+ required positional argument"
    r"|RunWorkflow\.run",
    re.IGNORECASE)


def _event_type():
    """Import the SDK EventType enum lazily (so ``--help`` works without the SDK)."""
    from temporalio.api.enums.v1 import EventType
    return EventType


def _started_payloads(events):
    """Return the WorkflowExecutionStarted input payload list (or [] if absent)."""
    et = _event_type()
    for ev in events:
        if ev.event_type == et.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED:
            return list(ev.workflow_execution_started_event_attributes.input.payloads)
    return []


def _is_stuck(events) -> bool:
    """True iff the LAST event is a failed/timed-out workflow task (churning)."""
    if not events:
        return False
    et = _event_type()
    return events[-1].event_type in (
        et.EVENT_TYPE_WORKFLOW_TASK_FAILED, et.EVENT_TYPE_WORKFLOW_TASK_TIMED_OUT)


def _is_timed_out(events) -> bool:
    """True iff the LAST event is specifically a WorkflowTaskTimedOut (no message)."""
    if not events:
        return False
    return events[-1].event_type == _event_type().EVENT_TYPE_WORKFLOW_TASK_TIMED_OUT


def _poison_seen(events) -> bool:
    """True iff any WorkflowTaskFailed message matches a known-terminal signature."""
    et = _event_type()
    for ev in events:
        if ev.event_type == et.EVENT_TYPE_WORKFLOW_TASK_FAILED:
            msg = ev.workflow_task_failed_event_attributes.failure.message or ""
            if _TERMINAL_FAILURE_RE.search(msg):
                return True
    return False


def _schedule_id(payloads) -> str | None:
    """Best-effort ``sched_<workflow_def_id>`` from the start payloads, for completeness.

    A 3-arg start has ``payload[1] == workflow_def_id`` (a JSON string); a legacy
    1-dict start carries the id under a ``workflow_id``-ish key. Never raises."""
    try:
        if len(payloads) >= 2:
            wid = json.loads(bytes(payloads[1].data).decode("utf-8"))
            return f"sched_{wid}" if isinstance(wid, str) and wid else None
        if len(payloads) == 1:
            obj = json.loads(bytes(payloads[0].data).decode("utf-8"))
            if isinstance(obj, dict):
                for k in ("workflow_id", "workflow_def_id", "workflowId", "id"):
                    if isinstance(obj.get(k), str) and obj[k]:
                        return f"sched_{obj[k]}"
    except (ValueError, UnicodeDecodeError, IndexError) as exc:
        logger.debug("schedule-id derive failed: %s", exc)
    return None


class _Candidate:
    """One classified running RunWorkflow execution."""

    __slots__ = ("wf_id", "run_id", "arity", "stuck", "timed_out", "poison",
                 "age_days", "sched_id")

    def __init__(self, wf_id, run_id, arity, stuck, timed_out, poison, age_days,
                 sched_id):
        self.wf_id, self.run_id, self.arity = wf_id, run_id, arity
        self.stuck, self.timed_out, self.poison = stuck, timed_out, poison
        self.age_days, self.sched_id = age_days, sched_id

    def is_orphan(self, *, min_age_days: int, require_poison_msg: bool) -> bool:
        if not self.stuck:
            return False  # only churning executions, never a healthy in-flight one.
        if self.age_days is not None and self.age_days < min_age_days:
            return False  # protect a JUST-failed transient run.
        if self.poison:
            return True   # message-proven terminal poison (sandbox / arity).
        # Else accept a timed-out-on-its-last-task execution (terminal-pathological),
        # unless the caller demands message-proven poison only.
        return self.timed_out and not require_poison_msg


def _connect_host() -> tuple[str, str]:
    """Resolve Temporal host+namespace from the config SoT. Fail-loud if unset."""
    from services.api.config import get_temporal_host, get_temporal_namespace
    host = get_temporal_host()
    if not host:
        raise SystemExit(
            "FATAL: AGENTOPS_TEMPORAL_HOST is unset — run this IN the worker pod "
            "(kubectl exec -n ho-agentops deploy/agentops-worker -- python ...).")
    return host, get_temporal_namespace()


async def _scan(client, limit: int) -> list[_Candidate]:
    """List candidate running RunWorkflow executions and classify each by history."""
    now = datetime.now(timezone.utc)
    out: list[_Candidate] = []
    count = 0
    async for ex in client.list_workflows(_QUERY):
        if count >= limit:
            logger.warning("scan limit %d reached — stopping enumeration", limit)
            break
        count += 1
        hist = await client.get_workflow_handle(ex.id, run_id=ex.run_id).fetch_history()
        events = list(hist.events)
        payloads = _started_payloads(events)
        age_days = (now - ex.start_time).days if ex.start_time is not None else None
        out.append(_Candidate(
            wf_id=ex.id, run_id=ex.run_id, arity=len(payloads),
            stuck=_is_stuck(events), timed_out=_is_timed_out(events),
            poison=_poison_seen(events), age_days=age_days,
            sched_id=_schedule_id(payloads)))
    logger.info("scanned %d running RunWorkflow execution(s)", count)
    return out


async def _terminate(client, c: _Candidate, reason: str) -> bool:
    """Best-effort terminate one execution + delete its derived schedule. Idempotent:
    an already-terminated execution or missing schedule is logged, not fatal."""
    ok = True
    handle = client.get_workflow_handle(c.wf_id, run_id=c.run_id)
    try:
        await handle.terminate(reason=reason)
        logger.info("TERMINATED %s (run_id=%s)", c.wf_id, c.run_id)
    except Exception as exc:  # noqa: BLE001 - best-effort janitor: one bad item must
        # not abort the batch; log loudly and continue (NOT silently swallowed).
        logger.warning("terminate failed for %s: %s", c.wf_id, exc)
        ok = False
    if c.sched_id:
        try:
            await client.get_schedule_handle(c.sched_id).delete()
            logger.info("deleted orphan schedule %s", c.sched_id)
        except Exception as exc:  # noqa: BLE001 - schedule delete is idempotent; a
            # missing schedule (the expected case here) is a no-op, never fatal.
            logger.debug("schedule delete (%s) no-op/failed: %s", c.sched_id, exc)
    return ok


async def _run(args) -> int:
    host, namespace = _connect_host()
    from temporalio.client import Client
    # Fail-loud: a connection error propagates (non-zero exit + traceback).
    client = await Client.connect(host, namespace=namespace)
    logger.info("connected to Temporal %s (namespace=%s)", host, namespace)

    candidates = await _scan(client, args.limit)
    orphans = [c for c in candidates if c.is_orphan(
        min_age_days=args.min_age_days, require_poison_msg=args.require_poison_msg)]

    logger.info(
        "predicate: last-event in {WorkflowTaskFailed,TimedOut} AND age>=%dd AND "
        "(terminal-poison-msg%s)", args.min_age_days,
        "" if args.require_poison_msg else " OR timed-out")
    logger.info("=> %d orphan(s) of %d running RunWorkflow execution(s)",
                len(orphans), len(candidates))
    for c in orphans:
        logger.info(
            "  ORPHAN wf_id=%s run_id=%s arity=%s stuck=%s timed_out=%s poison=%s "
            "age_days=%s sched=%s", c.wf_id, c.run_id, c.arity, c.stuck, c.timed_out,
            c.poison, c.age_days, c.sched_id or "-")

    if not args.apply:
        logger.info("DRY-RUN (default): nothing terminated. Re-run with --apply to "
                    "terminate the %d orphan(s) above.", len(orphans))
        return 0

    reason = ("stuck terminal-workflow-task RunWorkflow orphan — terminated by "
              "purge_legacy_orphan_runs (UC10-succeed R1)")
    failures = 0
    for c in orphans:
        if not await _terminate(client, c, reason):
            failures += 1
    logger.info("APPLY complete: %d terminated, %d failed (idempotent — safe to "
                "re-run)", len(orphans) - failures, failures)
    return 1 if failures else 0


def _parse_args(argv) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="(DEFAULT) list what would be terminated; change nothing.")
    mode.add_argument("--apply", action="store_true", default=False,
                      help="actually terminate the matched stuck orphans.")
    p.add_argument("--min-age-days", type=int, default=1,
                   help="only purge executions older than N days (default 1).")
    p.add_argument("--require-poison-msg", action="store_true", default=False,
                   help="require a known-terminal failure MESSAGE (drops the "
                        "timed-out-only case; strictest predicate).")
    p.add_argument("--limit", type=int, default=500,
                   help="max running RunWorkflow executions to enumerate.")
    args = p.parse_args(argv)
    if args.apply:  # --apply overrides the default-True --dry-run.
        args.dry_run = False
    return args


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_run(_parse_args(argv if argv is not None else sys.argv[1:])))


if __name__ == "__main__":
    raise SystemExit(main())
