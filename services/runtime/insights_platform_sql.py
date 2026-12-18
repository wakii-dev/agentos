"""The statements behind the platform summary (spec platform-overview-dashboard §Design; R-12).

Own file to keep ``insights_platform`` under its 500-LOC budget; the Python that runs them is
``insights_platform`` (``insights_tickets_read.fetch``). Static text with named parameters, like
``insights_tickets_sql``. Nothing here names a department or a workflow (rules G0 / P1.2): which
department a process belongs to is decided in Python by ``insights_tickets_read.domains_of``, the
ONE rule the ticket dashboard uses too, and handed to :data:`SUMMARY_SQL` as arrays.

R-12: every count, rate, percentile and distinct count is aggregated HERE, in ONE statement over
the runs of the two periods (``GROUPING SETS``); what comes back is one row per period / bucket /
process / department / weekday-hour, never one per run. The outcome class of a run is
:data:`OUTCOME_SQL`, built from the SAME status sets as ``insights_platform.outcome_of``.

``tenant`` = a tenant slug or ``NULL`` (every tenant): ``(%(tenant)s::text IS NULL OR … = …)``.
No statement writes.
"""
from __future__ import annotations

_TENANT = "(%(tenant)s::text IS NULL OR {col} = %(tenant)s::text)"

#: ``SET LOCAL statement_timeout`` (a parameter cannot follow ``SET``; ``set_config(…, true)`` is
#: the same thing, local to the transaction the summary statements share).
TIMEOUT_SQL = "SELECT set_config('statement_timeout', %(ms)s::text, true) AS statement_timeout"

#: Every tenant of the registry — the filter's choices, and what a ``tenant`` value is checked
#: against (a slug that is not here is a 422).
TENANTS_SQL = "SELECT slug AS id, display_name AS name FROM tenants ORDER BY slug"

#: The processes that have a run started in ``[start, end)`` (one row each, not one per run).
RUN_WORKFLOWS_SQL = f"""
SELECT DISTINCT r.workflow_id
FROM runs r
WHERE r.started_at >= %(start)s AND r.started_at < %(end)s
  AND {_TENANT.format(col='r.tenant_id')}
"""

#: The processes the summary talks about: the published ones of the tenant (the "published" and
#: "idle" numbers) and every process a run of the period names (``ids``). ``sample_run_id`` = its
#: newest run, whose pinned definition tells the department when ``workflows.domain`` is blank.
#: ``auto`` = the process has a schedule that is on (``enabled`` AND ``status = 'active'``; an
#: ``EXISTS``, so two live rows never double it): the "tự động" side of the top-processes split.
WORKFLOWS_SQL = f"""
SELECT w.id, w.name, w.tenant_id, w.worker_id, w.status,
       (SELECT r.run_id FROM runs r WHERE r.workflow_id = w.id
        ORDER BY r.started_at DESC LIMIT 1) AS sample_run_id,
       EXISTS (SELECT 1 FROM workflow_schedules s
               WHERE s.workflow_id = w.id AND s.enabled AND s.status = 'active') AS auto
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

#: The outcome class of a run (R-4) from its ``status`` and its ``approvals`` (how many
#: ``approvals`` rows it has, any status): the three status sets and the four class names are
#: parameters (``insights_platform.outcome_params``), so ``insights_platform.outcome_of`` stays
#: the one definition. A status in none of the sets is ``NULL`` — counted as ``unknown`` and
#: failed loud by the caller, never folded into a class.
OUTCOME_SQL = """CASE
        WHEN status = ANY(%(st_failed)s::text[]) THEN %(c_failed)s::text
        WHEN status = ANY(%(st_waiting)s::text[]) THEN %(c_running)s::text
        WHEN status = ANY(%(st_done)s::text[]) THEN
            CASE WHEN approvals > 0 THEN %(c_human)s::text ELSE %(c_full_auto)s::text END
    END"""

#: The statuses a run may have that no class covers (the first few), for the error message.
UNKNOWN_STATUS_SQL = f"""
SELECT DISTINCT r.status
FROM runs r
WHERE r.started_at >= %(start)s AND r.started_at < %(end)s
  AND {_TENANT.format(col='r.tenant_id')}
  AND (r.status IS NULL OR NOT r.status = ANY(%(st_known)s::text[]))
ORDER BY r.status
LIMIT 5
"""

#: The summary. ``wf_ids`` / ``wf_depts`` / ``wf_workers`` = the processes of
#: :data:`WORKFLOWS_SQL` with their department (``domains_of``) and owning worker, as parallel
#: arrays. Per run (the runs started in ``[start, end)``; ``cur`` = in the current period, the
#: rest is the previous one):
#:   * ``outcome`` (:data:`OUTCOME_SQL`); ``total_s`` = ``finished_at − started_at`` for a run that
#:     ended with a usable time (R-5); ``wait_t`` = the seconds on its decided approvals cut to
#:     the run (never above the total); ``machine_t`` = total − wait;
#:   * the worker = the run's, else its process's (``orphan`` = a process that is not in the
#:     arrays — failed loud by the caller);
#:   * ``b`` / ``cdept`` / ``ctenant`` / ``dow`` / ``hr`` = the bucket key (``unit`` / ``fmt``),
#:     the department, the tenant, the ISO weekday − 1 and the hour of start in ``tz`` — for the
#:     CURRENT period only (``NULL`` for the previous one, whose groups ``HAVING`` drops).
#: ``kind`` tells which grouping a row is; every row carries the same aggregates: ``n`` and the
#: four outcome counts, ``unknown`` / ``orphans`` (must be 0), ``workers`` = distinct ACTIVE
#: workers (``active``), ``total_q`` = ``[p50, p90]`` of ``total_s``, ``machine_q`` / ``wait_q`` =
#: p50 of the current period (``percentile_cont`` — linear, like ``insights_platform_parts``).
SUMMARY_SQL = f"""
WITH facts AS (
    SELECT r.tenant_id, r.workflow_id AS wf, r.status, r.started_at, r.finished_at,
           COALESCE(NULLIF(r.worker_id, ''), m.worker_id) AS worker_id,
           m.id IS NULL AS orphan, m.dept, a.approvals, a.wait_s,
           (r.started_at >= %(cur_start)s) AS cur,
           r.started_at AT TIME ZONE %(tz)s::text AS local_at
    FROM runs r
    LEFT JOIN unnest(%(wf_ids)s::text[], %(wf_depts)s::text[], %(wf_workers)s::text[])
              AS m(id, dept, worker_id) ON m.id = r.workflow_id
    CROSS JOIN LATERAL (
        SELECT COUNT(*)::int AS approvals,
               COALESCE(SUM(GREATEST(0::float8, EXTRACT(EPOCH FROM (
                            LEAST(x.decided_at, r.finished_at)
                            - GREATEST(x.created_at, r.started_at)))::float8))
                        FILTER (WHERE x.decided_at IS NOT NULL
                                  AND r.finished_at IS NOT NULL), 0)::float8 AS wait_s
        FROM approvals x WHERE x.run_id = r.run_id
    ) a
    WHERE r.started_at >= %(start)s AND r.started_at < %(end)s
      AND {_TENANT.format(col='r.tenant_id')}
), classed AS (
    SELECT f.*, {OUTCOME_SQL} AS outcome FROM facts f
), timed AS (
    SELECT c.*,
           CASE WHEN outcome IS DISTINCT FROM %(c_running)s::text
                 AND finished_at IS NOT NULL AND finished_at >= started_at
                THEN EXTRACT(EPOCH FROM (finished_at - started_at))::float8 END AS total_s
    FROM classed c
), base AS (
    SELECT t.cur, t.wf, t.outcome, t.orphan, t.worker_id, t.total_s, w.wait_t,
           t.total_s - w.wait_t AS machine_t,
           CASE WHEN t.cur THEN t.dept END AS cdept,
           CASE WHEN t.cur THEN t.tenant_id END AS ctenant,
           CASE WHEN t.cur THEN to_char(date_trunc(%(unit)s::text, t.local_at), %(fmt)s::text)
           END AS b,
           CASE WHEN t.cur THEN EXTRACT(ISODOW FROM t.local_at)::int - 1 END AS dow,
           CASE WHEN t.cur THEN EXTRACT(HOUR FROM t.local_at)::int END AS hr
    FROM timed t
    CROSS JOIN LATERAL (
        SELECT CASE WHEN t.total_s IS NOT NULL THEN LEAST(t.wait_s, t.total_s) END AS wait_t
    ) w
)
SELECT CASE WHEN GROUPING(wf) = 0 THEN 'workflow'
            WHEN GROUPING(dow) = 0 THEN 'heat'
            WHEN GROUPING(cdept) = 0 AND GROUPING(ctenant) = 0 THEN 'dept_tenant'
            WHEN GROUPING(cdept) = 0 AND GROUPING(b) = 0 THEN 'dept_bucket'
            WHEN GROUPING(cdept) = 0 THEN 'dept'
            WHEN GROUPING(b) = 0 THEN 'bucket'
            ELSE 'period' END AS kind,
       cur, wf, b, cdept, ctenant, dow, hr,
       COUNT(*)::int AS n,
       COUNT(*) FILTER (WHERE outcome = %(c_full_auto)s::text)::int AS full_auto,
       COUNT(*) FILTER (WHERE outcome = %(c_human)s::text)::int AS human,
       COUNT(*) FILTER (WHERE outcome = %(c_failed)s::text)::int AS failed,
       COUNT(*) FILTER (WHERE outcome = %(c_running)s::text)::int AS running,
       COUNT(*) FILTER (WHERE outcome IS NULL)::int AS unknown,
       COUNT(*) FILTER (WHERE orphan)::int AS orphans,
       COUNT(DISTINCT worker_id) FILTER (WHERE worker_id = ANY(%(active)s::text[]))::int AS workers,
       percentile_cont(ARRAY[0.5, 0.9]::float8[]) WITHIN GROUP (ORDER BY total_s) AS total_q,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY machine_t) FILTER (WHERE cur) AS machine_q,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY wait_t) FILTER (WHERE cur) AS wait_q
FROM base
GROUP BY GROUPING SETS ((cur), (cur, wf), (b), (cdept), (cdept, b), (cdept, ctenant), (dow, hr))
HAVING (GROUPING(b) = 1 OR b IS NOT NULL)
   AND (GROUPING(cdept) = 1 OR cdept IS NOT NULL)
   AND (GROUPING(ctenant) = 1 OR ctenant IS NOT NULL)
   AND (GROUPING(dow) = 1 OR dow IS NOT NULL)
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

__all__ = ["OUTCOME_SQL", "RUN_WORKFLOWS_SQL", "SUMMARY_SQL", "TENANTS_SQL", "TIMEOUT_SQL",
           "UNKNOWN_STATUS_SQL", "WORKERS_SQL", "WORKER_GROWTH_SQL", "WORKFLOWS_SQL",
           "WORKFLOW_GROWTH_SQL"]
