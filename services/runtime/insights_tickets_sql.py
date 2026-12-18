"""The statements behind the ticket dashboard (spec insights-ticket-dashboard §Design 2, 4).

Own file to keep ``insights_tickets`` under its 500-LOC budget; the Python that runs them and
joins their rows is ``insights_tickets_read``. Static text with named parameters
(``membership.fetch_rows``); the department's workflow / step / field names come from its pack
(``domain_packs.schema.InsightsConfig``) as PARAMETERS — no workflow is named here (rules G0 /
P1.2).

A pack workflow runs as ``<workflow>`` or, per tenant, ``<workflow>.<tenant>``: every match is
``workflow_id IN (%(wf)s, %(wf)s || '.' || <row tenant>)``.

The ticket rows are SEVERAL small statements joined in Python by ``(tenant_id, item_key)``, not
one: as one statement the planner misestimated the CTE joins and ran > 100 s on CI data while
each part alone took < 0.2 s (#3313). ``runs.outputs_json`` is large: the newest intake run of
a ticket is picked FIRST without reading it (run ids only), and only then are the title and the
request-type frame read for those run ids; likewise the "hold" value of a conclusion run is read
for the run ids of the tree only. A step result may keep its fields at the top level
or under ``output`` (the activity envelope), so every path is read both ways (``*_path`` then
``*_path_out``).
"""
from __future__ import annotations

from typing import Sequence

from .migrations.trigger_cursor import TABLE_SPAWNS
from .run_lineage import TICKET_ORIGIN

#: A run that ran to its end: ``degraded`` skipped an asked-for step but finished
#: (``store._RUN_TERMINAL_STATUSES``). The newest intake run prefers one; a reminder bucket is
#: "scanned" only by one.
COMPLETED = ("succeeded", "degraded")


def wf_match(column: str, param: str, tenant: str) -> str:
    """``<column>`` is the pack workflow ``%(param)s`` or its per-tenant copy."""
    return f"{column} IN (%({param})s::text, %({param})s::text || '.' || {tenant})"


def paths(*parts: str) -> tuple[list[str], list[str]]:
    """``(top-level path, path under the step's ``output``)`` of ``step, *rest``."""
    step, *rest = parts
    return [step, *rest], [step, "output", *rest]


def path_params(prefix: str, parts: Sequence[str] | None) -> dict[str, list[str] | None]:
    if not parts:
        return {f"{prefix}_path": None, f"{prefix}_path_out": None}
    top, out = paths(*parts)
    return {f"{prefix}_path": top, f"{prefix}_path_out": out}


_TENANTS = "(%(tenants)s::text[] IS NULL OR {col} = ANY(%(tenants)s::text[]))"

#: The tickets first seen at or after ``start`` — the ONE definition of "received" — and, with a
#: ``seen_end``, before it. A department that dates tickets by Jira's ``created`` passes no
#: ``seen_end``: a ticket created in the period was first seen at or after its start, whenever it
#: was first seen (the period is then cut in Python on the ``created`` of each; §Design 9a).
_SEEN = f"""
    SELECT s.tenant_id, s.item_key, MIN(s.claimed_at) AS received_at,
           MIN(s.workflow_id) AS intake_workflow_id
    FROM {TABLE_SPAWNS} s
    WHERE s.origin = '{TICKET_ORIGIN}' AND {wf_match('s.workflow_id', 'intake', 's.tenant_id')}
      AND {_TENANTS.format(col='s.tenant_id')}
    GROUP BY s.tenant_id, s.item_key
    HAVING MIN(s.claimed_at) >= %(start)s
       AND (%(seen_end)s::timestamptz IS NULL OR MIN(s.claimed_at) < %(seen_end)s::timestamptz)"""

#: Named tickets, two parallel arrays ``tenant_ids`` / ``keys``.
_WANTED = """wanted AS (
    SELECT * FROM unnest(%(tenant_ids)s::text[], %(keys)s::text[]) AS w(tenant_id, item_key)
)"""

#: (a) One row per ticket first seen in the range, newest first.
SEEN_SQL = f"""
WITH seen AS MATERIALIZED ({_SEEN}
)
SELECT f.tenant_id, f.item_key, f.received_at, f.intake_workflow_id,
       w.name AS intake_workflow_name
FROM seen f LEFT JOIN workflows w ON w.id = f.intake_workflow_id
ORDER BY f.received_at DESC, f.tenant_id, f.item_key
"""

#: (b) What the tree of runs of each named ticket says. The tree = every ``run_spawns`` run of the
#: ticket (any origin) + their ``parent_run_id`` children, recursively; ``UNION`` makes the walk
#: cycle-safe. A ticket with no run has no row. ``conclude_runs`` = the succeeded runs of the
#: conclusion workflow, oldest first (whether one concluded is told by its "hold" value, which
#: :data:`HOLD_SQL` reads for those runs only — ``outputs_json`` is large); ``has_other`` = a run
#: of a workflow other than the intake; ``has_conclude`` = a run of the conclusion workflow in
#: any status.
TREE_SQL = f"""
WITH RECURSIVE {_WANTED},
tree (tenant_id, item_key, run_id) AS (
    SELECT s.tenant_id, s.item_key, s.run_id
    FROM {TABLE_SPAWNS} s JOIN wanted f ON f.tenant_id = s.tenant_id AND f.item_key = s.item_key
    WHERE s.run_id IS NOT NULL
  UNION
    SELECT t.tenant_id, t.item_key, r.run_id
    FROM tree t JOIN runs r ON r.parent_run_id = t.run_id
)
SELECT t.tenant_id, t.item_key,
       BOOL_OR(NOT (r.status = ANY(%(terminal)s::text[]))) AS running,
       BOOL_OR(NOT {wf_match('r.workflow_id', 'intake', 't.tenant_id')}) AS has_other,
       BOOL_OR({wf_match('r.workflow_id', 'conclude', 't.tenant_id')}) AS has_conclude,
       ARRAY_AGG(r.run_id ORDER BY r.started_at, r.run_id)
           FILTER (WHERE r.status = 'succeeded'
                   AND {wf_match('r.workflow_id', 'conclude', 't.tenant_id')}) AS conclude_runs
FROM tree t JOIN runs r ON r.run_id = t.run_id
GROUP BY t.tenant_id, t.item_key
"""

#: (b2) The "hold" value of the named conclusion runs — a run that only asked the requester back
#: and kept the status (R-19); ``NULL`` = nothing stored there. Only that one value is read.
HOLD_SQL = """
SELECT r.run_id,
       COALESCE(r.outputs_json #> %(hold_path)s::text[],
                r.outputs_json #> %(hold_path_out)s::text[]) AS hold
FROM runs r WHERE r.run_id = ANY(%(run_ids)s::text[])
"""

#: The succeeded reads of the named tickets by the ticket-read skill (``read_skill``), with the
#: output of the step that made them: ``tool_invocations`` (skill, succeeded, argument =
#: the ticket key) → ``run_steps (run_id, step_id)``, as ``auto_run_failure.monitor_of``. A read
#: is made after the ticket was first seen, so only reads from a day before ``start`` are looked
#: at. ``{field}`` = a non-blank output field, at the top level or under ``output``.
_READS = """
FROM wanted q
JOIN tool_invocations t ON t.tenant_id = q.tenant_id AND t.skill_id = %(read_skill)s::text
     AND t.status = 'succeeded' AND t.request_redacted ->> %(key_param)s::text = q.item_key
     AND t.started_at >= %(start)s::timestamptz - INTERVAL '1 day'
JOIN run_steps s ON s.run_id = t.run_id AND s.step_id = t.step_id
"""


def _read_of(param: str, order: str) -> str:
    field = (f"NULLIF(BTRIM(COALESCE(s.outputs_json ->> %({param})s::text, "
             f"s.outputs_json #>> ARRAY['output', %({param})s::text])), '')")
    return f"""
WITH {_WANTED}
SELECT DISTINCT ON (q.tenant_id, q.item_key) q.tenant_id, q.item_key, {field} AS value
{_READS}
WHERE {field} IS NOT NULL
ORDER BY q.tenant_id, q.item_key, t.finished_at {order} NULLS LAST, t.started_at {order},
         t.idempotency_key
"""


#: (b3) The ticket's creation time (``created_field``) from its FIRST read that held one: it never
#: changes, the first read is the one closest to the ticket's birth.
CREATED_SQL = _read_of("created_field", "ASC")

#: (b4) The ticket's Monitor (``monitor_field``) from its NEWEST read that held one: a Monitor is
#: attached after the first read.
MONITOR_SQL = _read_of("monitor_field", "DESC")

#: (c) The newest intake run of each named ticket, WITHOUT reading ``outputs_json``: a run that
#: ran to its end (:data:`COMPLETED`) first, then the latest started.
NEWEST_INTAKE_SQL = f"""
WITH {_WANTED}
SELECT DISTINCT ON (s.tenant_id, s.item_key) s.tenant_id, s.item_key, r.run_id
FROM wanted q
JOIN {TABLE_SPAWNS} s ON s.tenant_id = q.tenant_id AND s.item_key = q.item_key
     AND s.origin = '{TICKET_ORIGIN}' AND {wf_match('s.workflow_id', 'intake', 's.tenant_id')}
JOIN runs r ON r.run_id = s.run_id
ORDER BY s.tenant_id, s.item_key, (r.status = ANY(%(completed)s::text[])) DESC,
         r.started_at DESC, r.run_id DESC
"""

#: (d) The title and the first request type of the named runs only (``run_id = ANY``); a path
#: left ``NULL`` reads nothing. The frame is a plain list or ``{"columns", "records": [...]}``.
INTAKE_FIELDS_SQL = """
SELECT r.run_id,
       COALESCE(r.outputs_json #>> %(title_path)s::text[],
                r.outputs_json #>> %(title_path_out)s::text[]) AS title,
       CASE jsonb_typeof(x.frame)
            WHEN 'array' THEN x.frame -> 0 ->> %(type_field)s::text
            WHEN 'object' THEN x.frame -> 'records' -> 0 ->> %(type_field)s::text
       END AS request_type
FROM runs r
CROSS JOIN LATERAL (
    SELECT COALESCE(r.outputs_json #> %(type_path)s::text[],
                    r.outputs_json #> %(type_path_out)s::text[]) AS frame
) x
WHERE r.run_id = ANY(%(run_ids)s::text[])
"""

#: (e) The failure rows of each named ticket: the status of the last one, and the open one
#: (a system failure before a "needs review"). A ticket with no failure row has no row.
FAILURES_SQL = f"""
WITH {_WANTED},
last_fail AS (
    SELECT DISTINCT ON (a.tenant_id, a.item_key) a.tenant_id, a.item_key, a.status
    FROM auto_run_failures a JOIN wanted q ON q.tenant_id = a.tenant_id AND q.item_key = a.item_key
    ORDER BY a.tenant_id, a.item_key, a.id DESC
),
open_fail AS (
    SELECT DISTINCT ON (a.tenant_id, a.item_key) a.tenant_id, a.item_key, a.kind,
           a.summary_code, a.summary_step, a.run_id, w.name AS workflow_name
    FROM auto_run_failures a JOIN wanted q ON q.tenant_id = a.tenant_id AND q.item_key = a.item_key
    LEFT JOIN workflows w ON w.id = a.workflow_id
    WHERE a.status = 'open'
    ORDER BY a.tenant_id, a.item_key, (a.kind = 'system') DESC, a.id DESC
)
SELECT lf.tenant_id, lf.item_key, lf.status AS last_failure_status, o.kind AS open_kind,
       o.summary_code AS open_code, o.summary_step AS open_step, o.run_id AS open_run_id,
       o.workflow_name AS open_workflow_name
FROM last_fail lf
LEFT JOIN open_fail o ON o.tenant_id = lf.tenant_id AND o.item_key = lf.item_key
"""

#: Finished scan runs of the reminder workflow started in ``[start, end)``, with their status
#: and only the two frames the count needs: the scanned tickets and the write step's ``report``.
REMINDER_RUNS_SQL = f"""
SELECT r.run_id, r.tenant_id, r.workflow_id, r.status, r.started_at, w.name AS workflow_name,
       COALESCE(r.outputs_json #> %(items_path)s::text[],
                r.outputs_json #> %(items_path_out)s::text[]) AS items,
       COALESCE(r.outputs_json #> %(report_path)s::text[],
                r.outputs_json #> %(report_path_out)s::text[]) AS report
FROM runs r LEFT JOIN workflows w ON w.id = r.workflow_id
WHERE {wf_match('r.workflow_id', 'wf', 'r.tenant_id')}
  AND r.started_at >= %(start)s AND r.started_at < %(end)s
  AND r.status = ANY(%(terminal)s::text[])
  AND {_TENANTS.format(col='r.tenant_id')}
ORDER BY r.started_at, r.run_id
"""

#: Approvals decided (approved / rejected) in ``[start, end)``, of a process whose domain is the
#: department or blank (blank is resolved by the pinned definition, ``domains_of_runs``).
APPROVALS_SQL = f"""
SELECT a.approval_id, a.run_id, a.step_id, a.status, a.decided_by, a.decided_at,
       r.tenant_id, r.workflow_id, w.name AS workflow_name, LOWER(COALESCE(w.domain, '')) AS domain
FROM approvals a
JOIN runs r ON r.run_id = a.run_id
LEFT JOIN workflows w ON w.id = r.workflow_id
WHERE a.status IN ('approved', 'rejected')
  AND a.decided_at >= %(start)s AND a.decided_at < %(end)s
  AND {_TENANTS.format(col='r.tenant_id')}
  AND LOWER(COALESCE(w.domain, '')) IN (%(department)s::text, '')
ORDER BY a.decided_at DESC, a.approval_id
"""

#: The ticket of each run (the nearest ``run_spawns`` ticket row up its ``parent_run_id``
#: chain), for a whole batch at once; ``UNION`` keeps the upward walk cycle-safe.
LINEAGE_SQL = f"""
WITH RECURSIVE up (start_id, run_id) AS (
    SELECT r.run_id, r.run_id FROM runs r WHERE r.run_id = ANY(%(run_ids)s::text[])
  UNION
    SELECT u.start_id, r.parent_run_id FROM up u JOIN runs r ON r.run_id = u.run_id
    WHERE r.parent_run_id IS NOT NULL
)
SELECT DISTINCT ON (u.start_id) u.start_id AS run_id, s.tenant_id, s.item_key
FROM up u JOIN {TABLE_SPAWNS} s ON s.run_id = u.run_id AND s.origin = '{TICKET_ORIGIN}'
ORDER BY u.start_id, s.claimed_at DESC
"""

#: Names of the department's workflows (the request-type label).
WORKFLOW_NAMES_SQL = """
SELECT name FROM workflows WHERE LOWER(domain) = %(department)s::text ORDER BY name
"""

#: ``workflows.domain`` of the named processes (lower-case, ``''`` = not set).
WORKFLOW_DOMAINS_SQL = """
SELECT id, LOWER(COALESCE(domain, '')) AS domain FROM workflows WHERE id = ANY(%(ids)s::text[])
"""

__all__ = ["APPROVALS_SQL", "COMPLETED", "CREATED_SQL", "FAILURES_SQL", "HOLD_SQL",
           "INTAKE_FIELDS_SQL", "LINEAGE_SQL", "MONITOR_SQL", "NEWEST_INTAKE_SQL",
           "REMINDER_RUNS_SQL", "SEEN_SQL", "TREE_SQL", "WORKFLOW_DOMAINS_SQL",
           "WORKFLOW_NAMES_SQL", "path_params", "paths", "wf_match"]
