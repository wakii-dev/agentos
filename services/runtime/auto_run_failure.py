"""The "Chạy lỗi" row of an auto run — opened, superseded and closed by what the run did
(spec approvals-rejected-block-failed-runs D-3, R-5).

Harness (rules.md §0): **Observability** — a run the ticket trigger started (directly or through
a ``handoff`` chain) that ends on a platform fault is not a business answer: it leaves one visible
row per (tenant, ticket, trigger) that a person can see, re-run or close, and its lifetime is
measurable (``created_at`` → ``closed_at``).

Called from ``run_waits.after_run_finished`` — the tail of ``Store.set_run_status``, the ONE run
status writer of both engines — after the terminal status committed. It never raises (R-7): a
fault here is logged and counted (``agentos_auto_run_failures_total{event="error"}``), the run
status stands.

Lifecycle written here (T-4 owns the two buttons):

* the run FAILED (``failed`` / ``partially_failed``) or the ledger holds a system fault
  (:func:`run_faults.system_faults`, also on a ``degraded`` / ``cancelled`` run) → any ``open`` row
  of the same key becomes ``superseded`` and a new ``open`` row is written (one transaction, the
  key locked); a run that failed with no fault of its own keeps the open row of a run it handed
  to (that row names the step / tool / hint). A rerun that opens a new row closes its waiting
  row as ``superseded`` and links the new row to it;
* the run SUCCEEDED with no system fault → the ``open`` row of the same key AND the same workflow,
  and the ``rerun_requested`` row this run was started for, become ``resolved_rerun``
  ("Chạy lại thành công");
* a degraded run without a fault or review code resolves the row waiting on it;
* a cancelled run without a fault changes nothing.

The summary is a CODE (``summary_code`` = the first fault's ``code``, else its ``reason``; a run
that failed without a tool fault = ``run_failed``): the screen composes the sentence from its own
label table, upstream text is never copied. The hint (``pat`` / ``sso`` + system + person) comes
from the SAME first fault, so the row says one thing.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from prometheus_client import Counter

from .migrations.approvals_ticket_guard import (
    RERUN_ANCESTOR_LIMIT,
    RERUN_ANCESTORS_SQL,
    RERUN_MATCH_ORDER_SQL,
    RERUN_STILL_FAILING_NOTE,
    RESOLVED_NOTE,
)
from .run_faults import Fault, system_faults
from .run_lineage import TicketRoot, ticket_root

logger = logging.getLogger("agentos.runtime.auto_run_failure")

FAILED_STATUSES = ("failed", "partially_failed")
RUN_FAILED = "run_failed"
SYSTEM_ACTOR = "system:auto_run_failure"
SUPERSEDED_NOTE = "Lượt sau lỗi nữa"
#: Closed label set of ``agentos_auto_run_failures_total{event}`` (T-4 counts the two buttons).
EVENTS = ("opened", "superseded", "resolved_rerun", "resolved_manual", "rerun_requested",
          "rerun_still_failing", "error")
AUTO_RUN_FAILURES = Counter("agentos_auto_run_failures_total",
                            "Failed auto-run rows by lifecycle event", ["event"])
#: Row kinds (``auto_run_failures.kind``, GitLab #2489).
KIND_SYSTEM = "system"
KIND_NEEDS_REVIEW = "needs_review"
#: A degraded run whose review code could not be worked out (definition / blackboard unreadable):
#: still a row a person can resolve, never a silent drop (spec ams-needs-review-queue D-2).
REVIEW_UNKNOWN = "review_unknown"
NEEDS_REVIEW_ROWS = Counter("agentos_auto_run_needs_review_total",
                            "Needs-review rows opened for degraded auto-runs, by code", ["code"])


@dataclass(frozen=True)
class MonitorSource:
    """Where a ticket's Monitor is read from: the OUTPUT CONTRACT of the skill that reads the
    ticket (not a step name, not a use case) — D-4 / OQ-1."""

    skill_id: str       # ``tool_invocations.skill_id`` of the ticket-read call
    key_param: str      # the request argument holding the ticket key
    email_field: str    # output fields of that skill
    name_field: str


#: Trigger tickets come from Jira only today; a second ticket source turns this into trigger
#: data (an issue is opened then, not now — spec §Autonomous Decisions).
TICKET_MONITOR_SOURCE = MonitorSource(
    skill_id="mcp_jira_jira_get_issue", key_param="issue_key",
    email_field="monitor_email", name_field="monitor_name")


def count(event: str, n: int = 1) -> None:
    """Count ``n`` lifecycle events (``event`` ∈ :data:`EVENTS`, else a programming error)."""
    if event not in EVENTS:
        raise ValueError(f"unknown auto_run_failures event {event!r}")
    if n:
        AUTO_RUN_FAILURES.labels(event).inc(n)


def _field(data: Any, name: str) -> str | None:
    """A non-empty string field of a step output, at the top level or under ``output``
    (the activity result flattens ``output`` beside its envelope)."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return None
    for scope in (data, data.get("output") if isinstance(data, dict) else None):
        value = scope.get(name) if isinstance(scope, dict) else None
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


#: How many ticket reads of one chain are looked at (newest first); a chain re-reads its ticket a
#: handful of times, so the bound only guards a pathological loop.
_MONITOR_READS_LIMIT = 20


def monitor_of(store: Any, conn: Any, root: TicketRoot,
               run_id: str | None = None) -> tuple[str | None, str | None]:
    """``(monitor_email, monitor_name)`` of the ticket, from the record of a step that already
    ran — the tool is never called again (it may be what is broken).

    A ticket can be read more than once and the Monitor is attached after the first read (the
    root run reads the ticket as it was created, a later run of the chain reads it with its
    Monitor). So every succeeded read of this ticket in ``run_id`` (the run that failed) and in
    the root run is a candidate: the failed run's reads come first, then the newest
    (``finished_at``); the first candidate whose output has a non-blank email wins, a read made
    before the Monitor existed is skipped.

    ``run_steps.skill_id`` / ``inputs_json`` of that step are NULL on the dev DB, so the step is
    found through the ledger (``tool_invocations``: the ticket-read skill, succeeded, argument =
    this ticket) and its output read from ``run_steps (run_id, step_id)``. Not found / blank ⇒
    ``(None, None)``: the row is then seen by admin and domain lead/auditor only (fail-closed)."""
    src = TICKET_MONITOR_SOURCE
    failed_run = run_id or root.root_run_id
    reads = store._fetchall(
        conn,
        "SELECT s.outputs_json FROM tool_invocations t "
        "JOIN run_steps s ON s.run_id = t.run_id AND s.step_id = t.step_id "
        "WHERE t.tenant_id = %s AND t.run_id IN (%s, %s) "
        "AND t.skill_id = %s AND t.status = 'succeeded' AND t.request_redacted ->> %s = %s "
        "ORDER BY (t.run_id = %s) DESC, t.finished_at DESC NULLS LAST LIMIT %s",
        (root.tenant_id, failed_run, root.root_run_id, src.skill_id, src.key_param,
         root.item_key, failed_run, _MONITOR_READS_LIMIT))
    for read in reads:
        data = read["outputs_json"]
        email = _field(data, src.email_field)
        if email:
            return email, _field(data, src.name_field)
    return None, None


def run_domain(store: Any, run_id: str, workflow_domain: Any = "") -> str:
    """The domain of a run's process, lower-case (``""`` = unknown) — the ONE rule a failed-run
    row and a decided approval are scoped by (``_approval_scope.domains_of_runs``, D-4):
    ``workflows.domain`` when set, else the ``domain`` the run's PINNED definition declares
    (``definition_for_activity``: the run's version, else the live row). A definition that cannot
    be read leaves the domain unknown and logs (fail-closed: admin + Monitor still see the row)."""
    declared: Any = workflow_domain
    if not str(declared or "").strip():
        try:
            from .workflow_versions.runtime_load import definition_for_activity

            run = store.get_run(run_id) or {}
            defn = definition_for_activity(store, str(run.get("workflow_id") or ""),
                                           run_id=run_id)[0] if run else {}
            declared = (defn or {}).get("domain")
        except Exception as exc:  # noqa: BLE001 - one unreadable definition hides one row
            logger.warning("domain of run %s unknown: %s", run_id, type(exc).__name__)
            return ""
    return declared.strip().lower() if isinstance(declared, str) else ""


#: Serialises every write of one (tenant, ticket, trigger) key (review P2-5): two runs of the same
#: ticket finishing at once would otherwise both supersede nothing and the second INSERT would hit
#: ``uq_auto_run_failures_open`` and roll its row back. Held to the end of the transaction.
_KEY_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"

#: Is an OPEN row of the key a run BELOW ``run_id`` in its handoff chain (review P2-3)? Walks
#: ``runs.parent_run_id`` up from each open row's run (bounded, like ``run_lineage``).
_DESCENDANT_OPEN_SQL = (
    "WITH RECURSIVE up (run_id, parent_run_id, depth) AS ("
    " SELECT r.run_id, r.parent_run_id, 0 FROM auto_run_failures f"
    " JOIN runs r ON r.run_id = f.run_id WHERE f.tenant_id = %s AND f.item_key = %s"
    " AND f.source_ref = %s AND f.status = 'open'"
    " UNION ALL SELECT r.run_id, r.parent_run_id, up.depth + 1 FROM runs r"
    " JOIN up ON r.run_id = up.parent_run_id WHERE up.depth < 32)"
    " SELECT 1 AS found FROM up WHERE up.run_id = %s AND up.depth > 0 LIMIT 1")

_WAITING_RERUN_SQL = f"""
    SELECT w.id AS waiting_id, w.rerun_count
    FROM auto_run_failures w
    JOIN runs candidate ON candidate.run_id = %s AND candidate.tenant_id = w.tenant_id
    JOIN LATERAL ({RERUN_ANCESTORS_SQL}) ancestor ON ancestor.run_id = w.rerun_run_id
    WHERE w.tenant_id = %s AND w.item_key = %s AND w.source_ref = %s AND w.status = %s
    ORDER BY {RERUN_MATCH_ORDER_SQL}
    LIMIT 1 FOR UPDATE OF w
"""


def _open(store: Any, conn: Any, root: TicketRoot, run_id: str, run_status: str,
          run: dict[str, Any], faults: list[Fault], *, kind: str = KIND_SYSTEM,
          review_code: str | None = None) -> list[str]:
    """Supersede the open row of this ticket + trigger, write the new one.

    A run that failed with NO fault of its own (``run_failed``) while a run it handed to already
    holds the open row (the child's precise step / tool / hint) keeps that row: the parent only
    failed because the child did, and its row would say less (review P2-3)."""
    first = faults[0] if faults else None
    key = (root.tenant_id, root.item_key, root.source_ref)
    # Store.set_run_status can deliver the same terminal status again.
    if store._fetchone(
        conn, "SELECT id FROM auto_run_failures WHERE tenant_id = %s AND item_key = %s "
              "AND source_ref = %s AND run_id = %s LIMIT 1", (*key, run_id)
    ):
        return []
    if kind == KIND_SYSTEM and first is None and store._fetchone(
            conn, _DESCENDANT_OPEN_SQL, (*key, run_id)):
        return []
    waiting = store._fetchone(
        conn, _WAITING_RERUN_SQL, (run_id, RERUN_ANCESTOR_LIMIT, *key, "rerun_requested"))
    events = []
    rerun_of_id, rerun_count = None, 0
    if waiting:
        rerun_of_id, rerun_count = waiting["waiting_id"], waiting["rerun_count"] + 1
        store._exec(conn, "UPDATE auto_run_failures SET status = %s, close_note = %s "
                          "WHERE id = %s", ("superseded", RERUN_STILL_FAILING_NOTE, rerun_of_id))
        events.append("rerun_still_failing")
    hint = first.hint_code if first else None
    email, name = monitor_of(store, conn, root, run_id)
    now = store._now()
    old = store._fetchall(
        conn, "UPDATE auto_run_failures SET status = 'superseded', closed_at = %s, "
              "closed_by = %s, close_note = %s WHERE tenant_id = %s AND item_key = %s "
              "AND source_ref = %s AND status = 'open' RETURNING id",
        (now, SYSTEM_ACTOR, SUPERSEDED_NOTE, *key))
    store._exec(
        conn,
        "INSERT INTO auto_run_failures (tenant_id, item_key, source_ref, root_run_id, run_id, "
        "workflow_id, domain, run_status, summary_code, summary_step, summary_tool, faults, "
        "monitor_email, monitor_name, hint_code, hint_system, hint_person, created_at, kind, "
        "rerun_of_id, rerun_count) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (*key, root.root_run_id, run_id, run["workflow_id"], run["domain"], run_status,
         review_code if kind == KIND_NEEDS_REVIEW else
         ((first.code or first.reason) if first else RUN_FAILED),
         first.step if first else None, first.tool if first else None,
         store._json([f.as_dict() for f in faults]), email, name, hint,
         first.server if hint else None, first.identity_sub if hint else None, now, kind,
         rerun_of_id, rerun_count))
    return events + ["superseded"] * len(old) + ["opened"]


def _resolve(store: Any, conn: Any, root: TicketRoot, run_id: str,
             run: dict[str, Any], *, close_open: bool = True) -> list[str]:
    """Close the direct rerun's waiting row and, on success, this workflow's open row."""
    rows = store._fetchall(
        conn,
        "UPDATE auto_run_failures SET status = 'resolved_rerun', closed_at = %s, closed_by = %s, "
        "close_note = %s WHERE tenant_id = %s AND item_key = %s AND source_ref = %s "
        "AND ((%s AND workflow_id = %s AND status = 'open') "
        "OR (status = 'rerun_requested' AND rerun_run_id = %s)) RETURNING id",
        (store._now(), SYSTEM_ACTOR, RESOLVED_NOTE, root.tenant_id, root.item_key,
         root.source_ref, close_open, run["workflow_id"], run_id))
    return ["resolved_rerun"] * len(rows)


def _apply(store: Any, conn: Any, run_id: str, run_status: str) -> list[str]:
    root = ticket_root(store, conn, run_id)
    if root is None:                      # a run no ticket started: nothing to show
        return []
    run = store._fetchone(
        conn, "SELECT r.workflow_id, COALESCE(w.domain, '') AS domain FROM runs r "
              "JOIN workflows w ON w.id = r.workflow_id WHERE r.run_id = %s", (run_id,))
    if run is None:
        return []
    run = {**dict(run), "domain": run_domain(store, run_id, run["domain"])}  # P3-1: pinned
    store._exec(conn, _KEY_LOCK_SQL,
                ("\x1f".join((root.tenant_id, root.item_key, root.source_ref)),))
    faults = system_faults(store, conn, run_id, tenant_id=root.tenant_id)
    if run_status in FAILED_STATUSES or faults:
        return _open(store, conn, root, run_id, run_status, run, faults)
    if run_status == "succeeded":
        return _resolve(store, conn, root, run_id, run)
    if run_status == "degraded":
        code = review_code_of(store, conn, run_id)
        if code:
            NEEDS_REVIEW_ROWS.labels(code=code).inc()
            return _open(store, conn, root, run_id, run_status, run, [],
                         kind=KIND_NEEDS_REVIEW, review_code=code)
        return _resolve(store, conn, root, run_id, run, close_open=False)
    return []


def review_code_of(store: Any, conn: Any, run_id: str) -> str | None:
    """The first ``review`` code (``run_terminal.review_codes``) of a degraded run, worked out
    again from the run's PINNED definition and its stored blackboard (``runs.inputs_json`` +
    ``runs.outputs_json``, which keeps every step result incl. skip records) — the same pure
    rule the engine degraded the run by, so no workflow code changes (no Temporal replay risk).

    ``None`` = no cause asked for review (today's behaviour). A definition that declares a review
    case but cannot be evaluated ⇒ :data:`REVIEW_UNKNOWN` (degrade-to-resolvable, R-2)."""
    from .specs.run_terminal import REVIEW_KEY, review_codes

    row = store._fetchone(conn, "SELECT workflow_id, inputs_json, outputs_json FROM runs "
                                "WHERE run_id = %s", (run_id,))
    if row is None:
        return None
    try:
        from .workflow_versions.runtime_load import definition_for_activity

        defn = definition_for_activity(store, str(row["workflow_id"]), run_id=run_id)[0] or {}
    except Exception as exc:  # noqa: BLE001 - unreadable definition: say so, do not guess
        logger.warning("review code of run %s: definition unreadable (%s)", run_id,
                       type(exc).__name__)
        return None
    steps = [s for s in (defn.get("steps") or []) if isinstance(s, dict)]
    if not any(REVIEW_KEY in json.dumps(s.get("degrade_when_skipped") or {}) for s in steps):
        return None
    outputs = _as_dict(row["outputs_json"])
    blackboard = {**_as_dict(row["inputs_json"]), **outputs}
    try:
        codes = review_codes(steps, outputs, vars_=blackboard)
    except Exception as exc:  # noqa: BLE001 - see docstring
        logger.warning("review code of run %s not resolved: %s", run_id, type(exc).__name__)
        return REVIEW_UNKNOWN
    return codes[0] if codes else None


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return dict(value) if isinstance(value, dict) else {}


def on_run_finished(store: Any, run_id: str, run_status: str) -> None:
    """Keep the failed-run row of ``run_id``'s ticket in step with how the run ended. Never
    raises (R-7); the events are counted after the transaction committed."""
    try:
        with store._conn() as conn:
            events = _apply(store, conn, run_id, run_status)
    except Exception as exc:  # noqa: BLE001 - R-7: never undoes the run status
        logger.warning("failed-run row of run %s (%s) not updated: %s", run_id, run_status, exc)
        count("error")
        return
    for event in events:
        count(event)


__all__ = ["AUTO_RUN_FAILURES", "EVENTS", "FAILED_STATUSES", "KIND_NEEDS_REVIEW", "KIND_SYSTEM",
           "REVIEW_UNKNOWN", "review_code_of", "MonitorSource", "RUN_FAILED",
           "TICKET_MONITOR_SOURCE", "count", "monitor_of", "on_run_finished", "run_domain"]
