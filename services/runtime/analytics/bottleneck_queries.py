"""Tenant-scoped, read-only SQL for the bottleneck-diagnosis signals (T-01/T-02).

Each function takes a ``store`` (PgStore, Postgres-only per rules.md §5) +
a ``tenant_id`` + a ``Window`` and returns plain dict rows — the same convention
as :mod:`services.runtime.metrics.value_queries` (which we mirror so a chain's
leader sees exactly their runs).

Percentiles (p50/p95) are NOT computed in SQL here; the raw wait/latency samples
are returned and aggregated in :mod:`bottleneck_scorer` in Python, which keeps
the analytics deterministic and easy to unit-test. On Postgres the production
fast-path is the ordered-set aggregate ``percentile_cont(0.95) WITHIN GROUP
(ORDER BY wait_ms)`` (documented inline) — computing in Python is a portability
choice, not a dialect requirement.

ALL queries are parameterized — never f-string interpolate ``tenant_id`` or any
filter value (security guardrail §4.1). The only interpolated fragments are the
fixed column expressions from :func:`_tenant_expr` / :func:`_domain_expr`, which
contain no user input.
"""
from __future__ import annotations

from typing import Any

# A window is a (start_iso, end_iso) pair of timezone-aware ISO timestamps.
Window = tuple[str, str]


# ── tenant / domain expressions (mirror value_queries) ────────────────────────
def _tenant_expr(store: Any) -> str:
    """SQL expression yielding a run's tenant.

    Prefers the indexed ``runs.tenant_id`` column, falling back to the chain
    claim embedded in ``inputs_json`` (the authoritative source recorded at run
    start, see ``routes_runs_views._run_chain``).
    """
    return "COALESCE(r.tenant_id, r.inputs_json->>'chain')"


def _domain_expr(store: Any) -> str:
    """SQL expression yielding a run's domain from ``inputs_json``."""
    return "r.inputs_json->>'domain'"


def _scope_clause(store: Any, params: list[Any], *, tenant_id: str | None,
                  window: Window, domain: str | None) -> str:
    """Build the shared ``WHERE`` body: tenant + window + optional domain.

    ``tenant_id=None`` means "no tenant predicate" (admin cross-tenant scope);
    callers that aggregate across tenants pass None deliberately. All values are
    appended to ``params`` as bind parameters (never interpolated).
    """
    clauses: list[str] = []
    if tenant_id is not None:
        clauses.append(f"{_tenant_expr(store)} = %s")
        params.append(tenant_id)
    clauses.append("r.started_at >= %s")
    params.append(window[0])
    clauses.append("r.started_at < %s")
    params.append(window[1])
    if domain:
        clauses.append(f"{_domain_expr(store)} = %s")
        params.append(domain)
    return " AND ".join(clauses)


# ── Signal 1: approval-gate wait samples (R-02) ──────────────────────────────
def gate_wait_samples(store: Any, *, tenant_id: str | None, window: Window,
                      domain: str | None = None) -> list[dict]:
    """Per-approval rows for the gate wait-time signal (R-02).

    Returns one row per approval within the window/scope, carrying the gate key
    ``(approver_role, step_id)``, the decided wait in ms (None when still
    pending), the created timestamp (for pending-age) and an evidence ref
    ``(run_id, approval_id, step_id)``.

    Production fast-path (Postgres) for the percentile aggregation downstream::

        percentile_cont(0.95) WITHIN GROUP (
            ORDER BY EXTRACT(EPOCH FROM (decided_at - created_at)) * 1000)

    Computed in Python here for portability (see module docstring).
    """
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = (
        "SELECT a.approval_id AS approval_id, a.run_id AS run_id, a.step_id AS step_id, "
        "a.approver_role AS approver_role, a.status AS status, "
        "a.created_at AS created_at, a.decided_at AS decided_at "
        "FROM approvals a JOIN runs r ON r.run_id = a.run_id "
        f"WHERE {where} ORDER BY a.created_at ASC"
    )
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        wait_ms = _duration_ms(rd.get("created_at"), rd.get("decided_at"))
        out.append({
            "approver_role": rd.get("approver_role") or "",
            "step_id": rd.get("step_id") or "",
            "run_id": rd.get("run_id"),
            "approval_id": rd.get("approval_id"),
            "status": (rd.get("status") or "").lower(),
            "created_at": rd.get("created_at"),
            "decided_at": rd.get("decided_at"),
            "wait_ms": wait_ms if (wait_ms is not None and wait_ms >= 0) else None,
        })
    return out


# ── Signal 2: escalation density (R-03) ──────────────────────────────────────
def escalation_rows(store: Any, *, tenant_id: str | None, window: Window,
                    domain: str | None = None) -> list[dict]:
    """Per policy-decision rows for the escalation-density signal (R-03).

    One row per ``policy_decisions`` entry joined to its invocation/run within
    scope, carrying ``(policy_name, worker_id, effect, reason, run_id)``. The
    scorer groups by ``(policy_name, worker_id)`` and divides escalate/require_human
    by total invocations.
    """
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = (
        "SELECT pd.policy_name AS policy_name, ai.worker_id AS worker_id, "
        "pd.effect AS effect, pd.reason AS reason, ai.run_id AS run_id, "
        "ai.task_id AS step_id, pd.invocation_id AS invocation_id "
        "FROM policy_decisions pd "
        "JOIN worker_invocations ai ON ai.invocation_id = pd.invocation_id "
        "JOIN runs r ON r.run_id = ai.run_id "
        f"WHERE {where}"
    )
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        out.append({
            "policy_name": rd.get("policy_name") or "",
            "worker_id": rd.get("worker_id") or "",
            "effect": (rd.get("effect") or "").lower(),
            "reason": rd.get("reason") or "",
            "run_id": rd.get("run_id"),
            "step_id": rd.get("step_id") or "",
            "invocation_id": rd.get("invocation_id"),
        })
    return out


# ── Signal 3: retry attempts per (worker, step) (R-04) ────────────────────────
def invocation_attempt_rows(store: Any, *, tenant_id: str | None, window: Window,
                            domain: str | None = None) -> list[dict]:
    """Per-invocation attempt rows for the retry-rate signal (R-04).

    One row per invocation in scope carrying ``(worker_id, step_id, run_id,
    correlation_id, attempt, error_code)``. The scorer groups invocation rows
    into logical attempt-groups (by ``(worker_id, step_id, run_id, correlation_id)``)
    and counts the fraction whose max attempt > 1, exposing the dominant
    ``error_code``.
    """
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = (
        "SELECT ai.worker_id AS worker_id, ai.task_id AS step_id, ai.run_id AS run_id, "
        "ai.correlation_id AS correlation_id, ai.attempt AS attempt, "
        "ai.error_code AS error_code "
        "FROM worker_invocations ai JOIN runs r ON r.run_id = ai.run_id "
        f"WHERE {where}"
    )
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        try:
            attempt = int(rd.get("attempt") or 1)
        except (TypeError, ValueError):
            attempt = 1
        out.append({
            "worker_id": rd.get("worker_id") or "",
            "step_id": rd.get("step_id") or "",
            "run_id": rd.get("run_id"),
            "correlation_id": rd.get("correlation_id") or "",
            "attempt": attempt,
            "error_code": rd.get("error_code") or "",
        })
    return out


# ── Signal 4: blocked blast radius per step (R-04) ───────────────────────────
def blocked_step_rows(store: Any, *, tenant_id: str | None, window: Window,
                      domain: str | None = None) -> list[dict]:
    """Run-step rows for the blocked-blast-radius signal (R-04).

    Returns every step in scope with its ``status`` + ``error``. The scorer
    parses the ``dag_scheduler`` blocked-propagation message
    ``"blocked by upstream failure: <step>"`` to attribute each blocked downstream
    step back to the originating step, then counts distinct downstream steps per
    origin (structural fan-out).
    """
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = (
        "SELECT rs.run_id AS run_id, rs.step_id AS step_id, rs.status AS status, "
        "rs.error AS error "
        "FROM run_steps rs JOIN runs r ON r.run_id = rs.run_id "
        f"WHERE {where}"
    )
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        out.append({
            "run_id": rd.get("run_id"),
            "step_id": rd.get("step_id") or "",
            "status": (rd.get("status") or "").lower(),
            "error": rd.get("error") or "",
        })
    return out


# ── Signal 5: handoff friction per (from, to) (R-04) ─────────────────────────
def handoff_rows(store: Any, *, tenant_id: str | None, window: Window,
                 domain: str | None = None) -> list[dict]:
    """Handoff rows for the handoff-friction signal (R-04).

    One row per handoff in scope: ``(from_worker_id, to_worker_id, status,
    created_at, run_id)``. The scorer derives failure-rate per
    ``(from_worker_id, to_worker_id)`` pair. Handoffs are joined to runs through
    their invocation (or via the direct ``run_id`` column for cross-domain hops).
    """
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = (
        "SELECT he.from_worker_id AS from_worker_id, he.to_worker_id AS to_worker_id, "
        "he.to_capability AS to_capability, he.status AS status, "
        "he.created_at AS created_at, ai.run_id AS run_id "
        "FROM handoff_events he "
        "JOIN worker_invocations ai ON ai.invocation_id = he.invocation_id "
        "JOIN runs r ON r.run_id = ai.run_id "
        f"WHERE {where}"
    )
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    out: list[dict] = []
    for row in rows:
        rd = dict(row)
        out.append({
            "from_worker_id": rd.get("from_worker_id") or "",
            "to_worker_id": rd.get("to_worker_id") or rd.get("to_capability") or "",
            "status": (rd.get("status") or "").lower(),
            "created_at": rd.get("created_at"),
            "run_id": rd.get("run_id"),
        })
    return out


def run_count(store: Any, *, tenant_id: str | None, window: Window,
              domain: str | None = None) -> int:
    """Number of runs in scope — the sample-size denominator for confidence (R-01)."""
    params: list[Any] = []
    where = _scope_clause(store, params, tenant_id=tenant_id, window=window, domain=domain)
    sql = f"SELECT COUNT(*) AS n FROM runs r WHERE {where}"
    with store._conn() as c:
        row = store._fetchone(c, sql, tuple(params))
    return int(dict(row).get("n") or 0) if row else 0


# ── helper ───────────────────────────────────────────────────────────────────
def _duration_ms(start: Any, end: Any) -> float | None:
    """Milliseconds between two timestamps that may be datetime or ISO strings.

    Shared shape with ``value_queries._duration_ms`` — kept local to avoid a
    cross-package import from the analytics layer into the metrics layer.
    """
    from datetime import datetime

    def _dt(v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        if isinstance(v, str):
            try:
                return datetime.fromisoformat(v.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    s, e = _dt(start), _dt(end)
    if s is None or e is None:
        return None
    return (e - s).total_seconds() * 1000.0
