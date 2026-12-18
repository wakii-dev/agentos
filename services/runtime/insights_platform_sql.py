"""The statements behind the platform summary (spec platform-overview-dashboard §Design).

Own file to keep ``insights_platform`` under its 500-LOC budget; the Python that runs them is
``insights_platform`` (``insights_tickets_read.fetch``). Static text with named parameters, like
``insights_tickets_sql``. Nothing here names a department or a workflow (rules G0 / P1.2): which
department a process belongs to is decided in Python by ``insights_tickets_read.domains_of``, the
ONE rule the ticket dashboard uses too.

``tenant`` = a tenant slug or ``NULL`` (every tenant): ``(%(tenant)s::text IS NULL OR … = …)``.
No statement writes.
"""
from __future__ import annotations

_TENANT = "(%(tenant)s::text IS NULL OR {col} = %(tenant)s::text)"

#: Every tenant of the registry — the filter's choices, and what a ``tenant`` value is checked
#: against (a slug that is not here is a 422).
TENANTS_SQL = "SELECT slug AS id, display_name AS name FROM tenants ORDER BY slug"

#: The runs started in ``[start, end)``: their outcome facts and their TIMES. ``approvals`` = how
#: many ``approvals`` rows the run has (any status — R-4); ``wait_s`` = the seconds the run
#: waited for a person: the sum of ``decided_at − created_at`` of its decided approvals, each
#: cut to ``[started_at, finished_at]`` of the run (R-5; a run with no ``finished_at`` has none).
#: ``outputs_json`` is never read.
RUNS_SQL = f"""
SELECT r.run_id, r.tenant_id, r.workflow_id, r.worker_id, r.status, r.started_at, r.finished_at,
       a.approvals, a.wait_s
FROM runs r
CROSS JOIN LATERAL (
    SELECT COUNT(*)::int AS approvals,
           COALESCE(SUM(GREATEST(0::float8, EXTRACT(EPOCH FROM (
                        LEAST(x.decided_at, r.finished_at) - GREATEST(x.created_at, r.started_at)
                    ))::float8)) FILTER (WHERE x.decided_at IS NOT NULL
                                           AND r.finished_at IS NOT NULL), 0)::float8 AS wait_s
    FROM approvals x WHERE x.run_id = r.run_id
) a
WHERE r.started_at >= %(start)s AND r.started_at < %(end)s
  AND {_TENANT.format(col='r.tenant_id')}
ORDER BY r.started_at, r.run_id
"""

#: The processes the summary talks about: the published ones of the tenant (the "published" and
#: "idle" numbers) and every process a run of the period names (``ids``). ``sample_run_id`` = its
#: newest run, whose pinned definition tells the department when ``workflows.domain`` is blank.
WORKFLOWS_SQL = f"""
SELECT w.id, w.name, w.tenant_id, w.worker_id, w.status,
       (SELECT r.run_id FROM runs r WHERE r.workflow_id = w.id
        ORDER BY r.started_at DESC LIMIT 1) AS sample_run_id
FROM workflows w
WHERE (w.status = 'published' AND {_TENANT.format(col='w.tenant_id')})
   OR w.id = ANY(%(ids)s::text[])
ORDER BY w.id
"""

#: The active digital workers of the tenant ("đang hoạt động").
WORKERS_SQL = f"""
SELECT w.worker_id FROM workers w
WHERE w.status = 'active' AND {_TENANT.format(col='w.tenant_id')}
ORDER BY w.worker_id
"""

#: Active workers per month of creation (``YYYY-MM`` in ``tz``) — the growth curve is the running
#: sum of these (R-7).
WORKER_GROWTH_SQL = f"""
SELECT to_char(date_trunc('month', w.created_at AT TIME ZONE %(tz)s::text), 'YYYY-MM') AS month,
       COUNT(*)::int AS n
FROM workers w
WHERE w.status = 'active' AND {_TENANT.format(col='w.tenant_id')}
GROUP BY 1
"""

#: Published processes per month of publication (``published_at``, else ``created_at``).
WORKFLOW_GROWTH_SQL = f"""
SELECT to_char(date_trunc('month', COALESCE(w.published_at, w.created_at)
                                   AT TIME ZONE %(tz)s::text), 'YYYY-MM') AS month,
       COUNT(*)::int AS n
FROM workflows w
WHERE w.status = 'published' AND {_TENANT.format(col='w.tenant_id')}
GROUP BY 1
"""

__all__ = ["RUNS_SQL", "TENANTS_SQL", "WORKERS_SQL", "WORKER_GROWTH_SQL", "WORKFLOWS_SQL",
           "WORKFLOW_GROWTH_SQL"]
