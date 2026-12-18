"""How long the digital worker took to move a ticket on Jira (spec insights-ticket-dashboard R-21,
§Design 9d).

Per ticket: the time from the first sighting (``received_at``, passed in) to the FIRST time the
digital worker moved it to each status, the total up to its LAST move, the status it ended on, and the
time it waited for a human approval before that last move.

Where it comes from — the ledger, never Jira (Jira has no history for a person's own moves):

* the ticket's tree of runs: every ``run_spawns`` run of the ticket (any origin) + their
  ``parent_run_id`` children (the same tree ``insights_tickets_sql.TREE_SQL`` walks);
* a move = a succeeded ``tool_invocations`` row of ``write_skill`` in that tree (or, when the row
  has no ``skill_id``, one whose ``tool_name`` is the pack's ``write_tool``), at
  ``finished_at``; the transition asked for is ``request_redacted ->> 'transition_id'``;
* its target status = the ``{id, to}`` element of the output of a ``list_skill`` step (likewise
  ``list_tool``) of the SAME
  run (``run_steps.outputs_json``, at the top level or under ``output``) with that id. No match
  ⇒ :data:`UNKNOWN`, still counted in the total;
* waiting = the sum of ``decided_at - created_at`` of the approvals decided (approved / rejected)
  in the tree no later than the last move.

The two skills are PARAMETERS (the pack's); no process, step or status name is written here
(rules G0 / P1.2). Several small static statements, batched by ``unnest`` of two arrays and
``run_id = ANY``; ``outputs_json`` is read only for the list steps of runs that made a move.
Averages, not medians (OQ-12).
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Iterable, Mapping

from .insights_tickets_read import Ticket, fetch
from .migrations.trigger_cursor import TABLE_SPAWNS
from .tools.mcp_schema_ddl import TABLE_INVOCATIONS

#: Status shown when no list output names the target of a move.
UNKNOWN = "unknown"
#: The request argument carrying the transition asked for, and the keys of one listed transition.
TRANSITION_ID_FIELD = "transition_id"
_ID_KEY, _TARGET_KEY, _NAME_KEY = "id", "to", "name"
#: How deep an output is searched for its ``{id, to}`` elements (the list sits at depth ≤ 3).
_MAX_DEPTH = 6

#: (a) Every run of each named ticket: its ``run_spawns`` runs + the ``parent_run_id`` children
#: (``UNION`` keeps the walk cycle-safe).
TREE_RUNS_SQL = f"""
WITH RECURSIVE wanted AS (
    SELECT * FROM unnest(%(tenant_ids)s::text[], %(keys)s::text[]) AS w(tenant_id, item_key)
),
tree (tenant_id, item_key, run_id) AS (
    SELECT s.tenant_id, s.item_key, s.run_id
    FROM {TABLE_SPAWNS} s JOIN wanted q ON q.tenant_id = s.tenant_id AND q.item_key = s.item_key
    WHERE s.run_id IS NOT NULL
  UNION
    SELECT t.tenant_id, t.item_key, r.run_id
    FROM tree t JOIN runs r ON r.parent_run_id = t.run_id
)
SELECT tenant_id, item_key, run_id FROM tree
"""

#: (b) The succeeded ``write_skill`` calls of the named runs (``outputs_json`` not touched). A call
#: made through a workflow step can have no ``skill_id`` in the ledger (only its ``tool_name``): it
#: counts when the pack names the skill's tool (``write_tool``; ``NULL`` = not named = skill id only).
MOVES_SQL = f"""
SELECT t.run_id, t.step_id, COALESCE(t.finished_at, t.started_at) AS moved_at,
       t.request_redacted ->> %(id_field)s::text AS transition_id
FROM {TABLE_INVOCATIONS} t
WHERE t.tenant_id = ANY(%(tenants)s::text[]) AND t.run_id = ANY(%(run_ids)s::text[])
  AND (t.skill_id = %(write_skill)s::text
       OR (t.skill_id IS NULL AND t.tool_name = %(write_tool)s::text))
  AND t.status = 'succeeded'
"""

#: (c) The output of each succeeded ``list_skill`` step of the named runs, once per step (a
#: retried step has several ledger rows); the ledger row finds the step as in ``monitor_of``.
#: Same skill-or-tool match as (b), with ``list_tool``.
LISTS_SQL = f"""
SELECT DISTINCT ON (s.run_id, s.step_id) s.run_id, s.step_id, t.finished_at, s.outputs_json
FROM {TABLE_INVOCATIONS} t
JOIN run_steps s ON s.run_id = t.run_id AND s.step_id = t.step_id
WHERE t.tenant_id = ANY(%(tenants)s::text[]) AND t.run_id = ANY(%(run_ids)s::text[])
  AND (t.skill_id = %(list_skill)s::text
       OR (t.skill_id IS NULL AND t.tool_name = %(list_tool)s::text))
  AND t.status = 'succeeded'
ORDER BY s.run_id, s.step_id, t.finished_at DESC NULLS LAST
"""

#: (d) The approvals decided in the named runs.
APPROVALS_SQL = """
SELECT a.run_id, a.created_at, a.decided_at
FROM approvals a
WHERE a.run_id = ANY(%(run_ids)s::text[]) AND a.status IN ('approved', 'rejected')
  AND a.decided_at IS NOT NULL
"""


def _empty() -> dict[str, Any]:
    return {"moved_by_worker": False, "moves": [], "total_seconds": None, "last_status": None,
            "waiting_seconds": None}


def _target_name(target: Any) -> str | None:
    """The status a listed transition leads to: a plain name, or an object carrying ``name``."""
    if isinstance(target, dict):
        target = target.get(_NAME_KEY)
    return target.strip() if isinstance(target, str) and target.strip() else None


def transition_targets(data: Any, _depth: int = 0) -> dict[str, str]:
    """``{transition id (text): status name}`` of every ``{id, to}`` element found in a step
    output, wherever the list sits (top level or under ``output``). An element whose target has
    no name is left out (its move then reads :data:`UNKNOWN`)."""
    if isinstance(data, str) and _depth == 0:
        try:
            data = json.loads(data)
        except ValueError:
            return {}
    if _depth > _MAX_DEPTH:
        return {}
    found: dict[str, str] = {}
    if isinstance(data, dict):
        name = _target_name(data.get(_TARGET_KEY))
        if data.get(_ID_KEY) is not None and name:
            found[str(data[_ID_KEY])] = name
            return found
        children: Iterable[Any] = data.values()
    elif isinstance(data, list):
        children = data
    else:
        return found
    for child in children:
        found.update(transition_targets(child, _depth + 1))
    return found


def _status_of(lists: list[tuple[datetime | None, dict[str, str]]], transition_id: str | None,
               at: datetime) -> str:
    """The target of a move: the NEWEST list of its run made no later than the move that names
    the id, else the newest list that names it, else :data:`UNKNOWN`."""
    if transition_id is None:
        return UNKNOWN
    named = sorted(((fin if fin is not None else at, mapping[transition_id])
                    for fin, mapping in lists if transition_id in mapping), key=lambda c: c[0])
    before = [c for c in named if c[0] <= at]
    pick = before or named
    return pick[-1][1] if pick else UNKNOWN


def _group(rows: Iterable[Mapping[str, Any]], key: str) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        out.setdefault(str(row[key]), []).append(row)
    return out


def _one(received: datetime, moves: list[tuple[datetime, str]], waits: list[tuple[datetime, float]]
         ) -> dict[str, Any]:
    """The timing of one ticket from its moves ``(at, status)`` and its decided approvals
    ``(decided_at, waited_seconds)``. A move before ``received`` counts as 0 s (never negative)."""
    if not moves:
        return _empty()
    moves = sorted(moves, key=lambda m: m[0])
    first: dict[str, datetime] = {}
    for at, status in moves:
        first.setdefault(status, at)
    last_at, last_status = moves[-1]
    return {
        "moved_by_worker": True,
        "moves": [{"status": s, "at": at, "seconds": max(0.0, (at - received).total_seconds())}
                  for s, at in first.items()],
        "total_seconds": max(0.0, (last_at - received).total_seconds()),
        "last_status": last_status,
        "waiting_seconds": sum(w for decided, w in waits if decided <= last_at)}


def timing_rows(store: Any, *, tickets: list[dict[str, Any]], write_skill: str, list_skill: str,
                write_tool: str | None = None, list_tool: str | None = None
                ) -> dict[Ticket, dict[str, Any]]:
    """``{(tenant_id, item_key): timing}`` of each ticket (``tenant_id``, ``item_key``,
    ``received_at``): ``moved_by_worker``, ``moves`` = ``[{status, at, seconds}]`` (first arrival
    at each status, in time order), ``total_seconds`` (to the last move), ``last_status``,
    ``waiting_seconds``. No move ⇒ ``moved_by_worker`` False and the numbers ``None``.
    ``write_tool`` / ``list_tool`` = the tool each skill calls: a ledger row with no ``skill_id``
    still counts when its ``tool_name`` is that tool."""
    received = {(t["tenant_id"], str(t["item_key"])): t["received_at"] for t in tickets}
    if not received:
        return {}
    named = sorted(received)
    tree = fetch(store, TREE_RUNS_SQL, {"tenant_ids": [t for t, _ in named],
                                        "keys": [k for _, k in named]})
    runs_of: dict[Ticket, set[str]] = {t: set() for t in named}
    for r in tree:
        runs_of[(r["tenant_id"], str(r["item_key"]))].add(str(r["run_id"]))
    run_ids = sorted({run for runs in runs_of.values() for run in runs})
    moves = (fetch(store, MOVES_SQL, {
        "tenants": sorted({t for t, _ in named}), "run_ids": run_ids, "write_skill": write_skill,
        "write_tool": write_tool, "id_field": TRANSITION_ID_FIELD}) if run_ids else [])
    by_run = _group(moves, "run_id")
    moved = [t for t in named if any(run in by_run for run in runs_of[t])]
    lists = _lists(store, named, sorted(by_run), list_skill, list_tool)
    waits = _waits(store, sorted({run for t in moved for run in runs_of[t]}))
    out: dict[Ticket, dict[str, Any]] = {}
    for ticket in named:
        picked, waited = [], []
        for run in sorted(runs_of[ticket]):
            picked += [(m["moved_at"], _status_of(lists.get(run, []), m["transition_id"],
                                                  m["moved_at"]))
                       for m in by_run.get(run, [])]
            waited += waits.get(run, [])
        out[ticket] = _one(received[ticket], picked, waited)
    return out


def _lists(store: Any, named: list[Ticket], run_ids: list[str], list_skill: str,
           list_tool: str | None) -> dict[str, list[tuple[datetime | None, dict[str, str]]]]:
    """``{run_id: [(finished_at, {id: status})]}`` of the list steps of ``run_ids``."""
    if not run_ids:
        return {}
    rows = fetch(store, LISTS_SQL, {"tenants": sorted({t for t, _ in named}), "run_ids": run_ids,
                                    "list_skill": list_skill, "list_tool": list_tool})
    out: dict[str, list[tuple[datetime | None, dict[str, str]]]] = {}
    for r in rows:
        out.setdefault(str(r["run_id"]), []).append(
            (r["finished_at"], transition_targets(r["outputs_json"])))
    return out


def _waits(store: Any, run_ids: list[str]) -> dict[str, list[tuple[datetime, float]]]:
    """``{run_id: [(decided_at, seconds waited)]}`` of the decided approvals of ``run_ids``."""
    if not run_ids:
        return {}
    out: dict[str, list[tuple[datetime, float]]] = {}
    for r in fetch(store, APPROVALS_SQL, {"run_ids": run_ids}):
        out.setdefault(str(r["run_id"]), []).append(
            (r["decided_at"], max(0.0, (r["decided_at"] - r["created_at"]).total_seconds())))
    return out


def _avg(values: list[float]) -> dict[str, Any]:
    return {"avg_seconds": sum(values) / len(values) if values else None, "count": len(values)}


def summarize(timings: Mapping[Ticket, Mapping[str, Any]] | Iterable[Mapping[str, Any]]
              ) -> dict[str, Any]:
    """The averages of the screen: ``{"total": {avg_seconds, count}, "statuses": [{status,
    avg_seconds, count}]}`` — a MEAN over the tickets that have the number (OQ-12); a ticket the
    digital worker did not move is left out. Statuses run from the quickest to the slowest on average."""
    rows = list(timings.values() if isinstance(timings, Mapping) else timings)
    per_status: dict[str, list[float]] = {}
    for row in rows:
        for move in row.get("moves") or []:
            per_status.setdefault(move["status"], []).append(move["seconds"])
    statuses = sorted(({"status": s, **_avg(v)} for s, v in per_status.items()),
                      key=lambda x: (x["avg_seconds"], x["status"]))
    totals = [r["total_seconds"] for r in rows if r.get("total_seconds") is not None]
    return {"total": _avg(totals), "statuses": statuses}


__all__ = ["APPROVALS_SQL", "LISTS_SQL", "MOVES_SQL", "TREE_RUNS_SQL", "TRANSITION_ID_FIELD",
           "UNKNOWN", "summarize", "timing_rows", "transition_targets"]
